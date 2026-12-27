"""Versões humanas independentes dos eventos parciais e finais do reconhecimento."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class Revision:
    number: int
    date: str
    changes: dict[int, tuple[str, str | None]]


def current_revision(conn: sqlite3.Connection, kind: str, sid: str) -> int:
    return conn.execute(
        "SELECT coalesce(max(revision),0) FROM review_versions WHERE source_type=? AND source_id=?",
        (kind, sid),
    ).fetchone()[0]


def read_revision(conn, kind, sid, number=None) -> Revision:
    if number is None:
        number = current_revision(conn, kind, sid)
    if number == 0:
        return Revision(0, "Original", {})
    row = conn.execute(
        "SELECT created_at,changes FROM review_versions WHERE source_type=? AND source_id=? AND revision=?",
        (kind, sid, number),
    ).fetchone()
    if not row:
        raise ValueError("Versão indisponível. Reabra a sessão.")
    return Revision(number, row[0], {int(k): tuple(v) for k, v in json.loads(row[1]).items()})


def save_revision(conn, kind, sid, original, edits, expected, limit) -> int:
    """Chamado em transação de escrita. Cada versão é relativa ao original imutável."""
    previous = read_revision(conn, kind, sid)
    if previous.number != expected:
        raise ValueError("A sessão mudou em outra janela. Guarde seu rascunho e reabra a sessão.")
    if limit < 1 or not original:
        raise ValueError("A sessão precisa de falas e de pelo menos uma revisão.")
    base = {s.idx: (s.text, s.speaker) for s in original}
    if edits.keys() - base.keys():
        raise ValueError("Trecho não encontrado.")
    changes = {i: pair for i, pair in edits.items() if pair != base[i]}
    if changes == previous.changes:
        return previous.number
    rev = expected + 1
    conn.execute(
        "INSERT INTO review_versions(source_type,source_id,revision,changes) VALUES(?,?,?,?)",
        (kind, sid, rev, json.dumps(changes, ensure_ascii=False)),
    )
    conn.execute("DELETE FROM review_fts WHERE source_type=? AND source_id=?", (kind, sid))
    conn.executemany(
        "INSERT INTO review_fts(source_type,source_id,idx,text) VALUES (?,?,?,?)",
        ((kind, sid, i, changes.get(i, pair)[0]) for i, pair in base.items()),
    )
    conn.execute(
        "DELETE FROM review_versions WHERE source_type=? AND source_id=? AND revision<=?",
        (kind, sid, rev - limit),
    )
    return rev
