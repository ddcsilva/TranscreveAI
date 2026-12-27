"""A biblioteca só gerencia as próprias faixas. Originais importados não entram aqui."""

from __future__ import annotations

import json
import os
import sqlite3
import stat
import uuid
import wave
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

from app.core.config import get_settings

RATE = 16000
TRACKS = ("mic", "loopback")


@dataclass(frozen=True)
class Preferences:
    folder: str = ""
    keep_days: int = 0
    revisions: int = 20

    @property
    def root(self):
        return Path(self.folder) if self.folder else get_settings().data_dir / "recordings"

    @classmethod
    def load(cls, conn):
        row = conn.execute("SELECT value FROM settings WHERE key='library'").fetchone()
        return cls(**json.loads(row[0])) if row else cls()

    def save(self, conn):
        if not self.root.is_absolute() or not 0 <= self.keep_days <= 36500 or self.revisions < 1:
            raise ValueError("Confira a pasta e os limites da biblioteca.")
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not self.root.is_dir() or not os.access(self.root, os.W_OK):
            raise ValueError("Não foi possível gravar na pasta.")
        conn.execute(
            "INSERT OR REPLACE INTO settings VALUES('library',?)", (json.dumps(vars(self)),)
        )


def _identity(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("A faixa foi substituída.")
    return f"{info.st_dev}:{info.st_ino}:{info.st_size}:{info.st_mtime_ns}:{info.st_ctime_ns}"


def _directory(row):
    token = row["token"]
    name = row["folder"]
    root = Path(row["root"])
    if (
        not root.is_absolute()
        or uuid.UUID(hex=token).hex != token
        or Path(name).name != name
        or not name.endswith("-" + token)
        or row["source"] not in TRACKS
    ):
        raise ValueError("Referência de gravação inválida.")
    folder = root / name
    if (
        folder.resolve(strict=True) != folder
        or (folder / ".owner").is_symlink()
        or (folder / ".owner").read_text() != token
    ):
        raise ValueError("Pasta de gravação indisponível ou substituída.")
    return folder


def _path(row):
    path = _directory(row) / (row["source"] + ".wav")
    if _identity(path) != row["identity"]:
        raise ValueError("A faixa foi alterada.")
    return path


def tracks(conn, sid):
    return conn.execute(
        "SELECT * FROM recording_tracks WHERE session_id=? ORDER BY source DESC", (sid,)
    ).fetchall()


def media_paths(conn, sid):
    return {row["source"]: _path(row) for row in tracks(conn, sid) if row["state"] != "writing"}


def enqueue_removal(conn, sid):
    """Registrar dentro da transação de exclusão. Só tocar no disco após o commit."""
    if any(r["state"] == "writing" for r in tracks(conn, sid)):
        raise ValueError("Aguarde a finalização da gravação.")
    conn.execute(
        """INSERT OR IGNORE INTO pending_deletions(token,source,root,folder,identity)
        SELECT token,source,root,folder,identity FROM recording_tracks WHERE session_id=?""",
        (sid,),
    )
    conn.execute("DELETE FROM recording_tracks WHERE session_id=?", (sid,))


def retry_deletions(conn):
    """Sem acesso ao diretório original, conservar o pedido mesmo depois de reiniciar."""
    for row in conn.execute("SELECT * FROM pending_deletions").fetchall():
        try:
            directory = _directory(row)
            path = directory / (row["source"] + ".wav")
            try:
                _path(row)
            except FileNotFoundError:
                # Uma tentativa anterior pode ter parado entre unlink e DELETE.
                _directory(row)
            else:
                if conn.execute("SELECT 1 FROM media_files WHERE path=?", (str(path),)).fetchone():
                    continue
                path.unlink()
            conn.execute(
                "DELETE FROM pending_deletions WHERE token=? AND source=?",
                (row["token"], row["source"]),
            )
            if not conn.execute(
                "SELECT 1 FROM pending_deletions WHERE token=?", (row["token"],)
            ).fetchone():
                (directory / ".owner").unlink()
                directory.rmdir()  # falha sem remover conteúdo alheio
        except (OSError, ValueError):
            continue
    return conn.execute("SELECT count(*) FROM pending_deletions").fetchone()[0]


def remove_audio(conn, sid):
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        enqueue_removal(conn, sid)
    return retry_deletions(conn)


def due_sessions(conn, days, now=None):
    if not days:
        return []
    cutoff = (now or datetime.now(UTC)) - timedelta(days=days)
    return [
        row[0]
        for row in conn.execute(
            """
        SELECT t.session_id FROM recording_tracks t JOIN realtime_sessions s ON t.session_id=s.id
        WHERE s.status IN ('finished','partial') AND julianday(s.finished_at)<=julianday(?)
        GROUP BY t.session_id HAVING max(t.protected)=0 AND max(t.state='writing')=0
    """,
            (cutoff.isoformat(),),
        )
    ]


def cleanup(conn, now=None):
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        for sid in due_sessions(conn, Preferences.load(conn).keep_days, now):
            enqueue_removal(conn, sid)
    return retry_deletions(conn)


class Recorder:
    """PCM 16 bits com cabeçalho atualizado por bloco, reproduzível após interrupção."""

    def __init__(self, conn: sqlite3.Connection, sid: str, sources: tuple[str, ...]):
        if not sources or set(sources) - set(TRACKS):
            raise ValueError("Fonte inválida")
        self.conn = conn
        self.sid = sid
        self.frames = 0
        self._stack = ExitStack()
        self.streams = {}
        token = uuid.uuid4().hex
        root = Preferences.load(conn).root.resolve()
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.directory = root / (datetime.now().strftime("%Y-%m-%d_%H-%M-%S-") + token)
        self.directory.mkdir(mode=0o700)
        marker = self.directory / ".owner"
        marker.write_text(token)
        try:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                for source in sources:
                    path = self.directory / (source + ".wav")
                    file = self._stack.enter_context(path.open("xb"))
                    stream = self._stack.enter_context(wave.open(file, "wb"))  # noqa: SIM115
                    stream.setparams((1, 2, RATE, 0, "NONE", ""))
                    stream.writeframes(b"")
                    self.streams[source] = stream
                    conn.execute(
                        """INSERT INTO recording_tracks(session_id,source,root,folder,token,identity)
                        VALUES(?,?,?,?,?,?)""",
                        (sid, source, str(root), self.directory.name, token, _identity(path)),
                    )
        except Exception:
            self._stack.close()
            for name in self.streams:
                (self.directory / (name + ".wav")).unlink(missing_ok=True)
            marker.unlink(missing_ok=True)
            self.directory.rmdir()
            raise

    def write(self, blocks):
        size = len(next(iter(blocks.values())))
        if any(len(blocks[k]) != size for k in self.streams):
            raise ValueError("Faixas de duração diferente.")
        for name, stream in self.streams.items():
            pcm = (np.clip(blocks[name], -1, 1) * 32767).astype("<i2")
            stream.writeframes(pcm.tobytes())
        self.frames += size

    def close(self, partial=False):
        try:
            self._stack.close()
        except OSError:
            partial = True
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            for source in self.streams:
                path = self.directory / (source + ".wav")
                old = self.conn.execute(
                    "SELECT identity FROM recording_tracks WHERE session_id=? AND source=?",
                    (self.sid, source),
                ).fetchone()[0]
                try:
                    identity = _identity(path)
                    if identity.split(":")[:2] != old.split(":")[:2]:
                        raise ValueError("Arquivo substituído")
                except (OSError, ValueError):
                    identity = old
                    partial = True
                self.conn.execute(
                    "UPDATE recording_tracks SET frames=?,identity=?,state=? WHERE session_id=? AND source=?",
                    (self.frames, identity, "partial" if partial else "ready", self.sid, source),
                )
        return not partial
