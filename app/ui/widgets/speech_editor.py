"""Leitura, revisão e áudio de uma sessão.

O texto é salvo sozinho pouco depois da edição. A versão na tela só muda quando o
banco confirma, e sair da sessão espera o que estiver pendente.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QHBoxLayout,
    QInputDialog,
    QLineEdit,
    QMenu,
    QMessageBox,
    QSlider,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from app.database.library import Preferences, media_paths
from app.database.session_service import SessionDetail, SessionService, fold
from app.realtime.playback import Player
from app.ui.formatting import duration
from app.ui.tasks import Tasks
from app.ui.theme import theme
from app.ui.widgets.controls import button, label
from app.ui.widgets.speech_table import SPEAKER, TEXT, SpeechTable
from app.ui.widgets.versions import VersionsDialog

TRACK_NAMES = {"mic": "Microfone", "loopback": "Computador", "file": "Arquivo"}
ENDED = ("completed", "finished", "partial", "failed")


def _write(key, edits, expected, restore):
    with closing(SessionService()) as svc:
        limit = Preferences.load(svc._conn).revisions
        number = svc.save_edits(*key, edits, expected, limit, restore=restore)
        detail = svc.get_session_detail(*key) if restore is not None else None
        return number, svc.versions(*key), detail


def _load_media(key, title: str):
    """Versões e mídia. Sem acesso ao áudio, a revisão do texto continua possível."""
    with closing(SessionService()) as svc:
        versions = svc.versions(*key)
        if key[0] == "batch":
            path = Path(title)
            paths = {"file": path} if path.is_file() else {}
        else:
            try:
                paths = media_paths(svc._conn, key[1])
            except (OSError, ValueError):
                paths = {}
    return versions, paths


class SpeechEditor(QWidget):
    status = Signal(str)
    saved = Signal(int)
    reload_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.tasks = Tasks(self)
        self.key: tuple[str, str] | None = None
        self.detail: SessionDetail | None = None
        self.segments = []
        self.pending: dict[int, tuple[str, str]] = {}
        self.saving = False
        self.version = 0
        self.versions: list[tuple[int, str]] = []
        self.player: Player | None = None
        self._then: Callable[[], object] | None = None
        self._stay: Callable[[], object] | None = None
        self._autosave = QTimer(self)
        self._autosave.setSingleShot(True)
        self._autosave.setInterval(900)
        self._autosave.timeout.connect(self.save)
        self._clock = QTimer(self)
        self._clock.setInterval(80)
        self._clock.timeout.connect(self._tick)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._find_bar())
        self.table = SpeechTable()
        self.table.itemChanged.connect(self._edited)
        self.table.play_requested.connect(self._play_row)
        self.table.toggle_requested.connect(self.toggle)
        layout.addWidget(self.table, 1)
        layout.addWidget(self._transport())

    # ── Construção ────────────────────────────────────────────────────────

    def _find_bar(self) -> QWidget:
        self.find_bar = QWidget()
        layout = QHBoxLayout(self.find_bar)
        layout.setContentsMargins(0, 10, 0, 6)
        layout.setSpacing(6)
        self.find = QLineEdit()
        self.find.setPlaceholderText("Localizar fala ou nome")
        self.find.setClearButtonEnabled(True)
        self.find.setAcceptDrops(False)
        self.find.textChanged.connect(lambda _: self._find_changed())
        self.find.returnPressed.connect(self.next_match)
        layout.addWidget(self.find, 1)
        self.find_count = label("", "small")
        layout.addWidget(self.find_count)
        layout.addWidget(
            button(slot=self.previous_match, kind="quiet", icon="up", tip="Resultado anterior")
        )
        layout.addWidget(
            button(slot=self.next_match, kind="quiet", icon="down", tip="Próximo resultado")
        )
        layout.addWidget(
            button(slot=self.close_find, kind="quiet", icon="close", tip="Fechar busca")
        )
        self.find_bar.hide()
        return self.find_bar

    def _transport(self) -> QWidget:
        self.transport = QWidget()
        layout = QHBoxLayout(self.transport)
        layout.setContentsMargins(0, 10, 0, 0)
        layout.setSpacing(12)
        self.play_button = button("Ouvir", self.toggle, icon="play", tip="Ouvir ou pausar (Espaço)")
        layout.addWidget(self.play_button)
        self.seek = QSlider(Qt.Orientation.Horizontal)
        self.seek.setAccessibleName("Posição da reprodução")
        self.seek.sliderReleased.connect(self._jump)
        self.seek.actionTriggered.connect(self._seek_action)
        layout.addWidget(self.seek, 1)
        self.clock = label("", "small")
        layout.addWidget(self.clock)
        self.audio_info = label("", "small")
        layout.addWidget(self.audio_info, 1)
        self.volume_button = button(kind="quiet", icon="sound", tip="Volume")
        self.volume_menu = QMenu(self)
        self.volume_button.setMenu(self.volume_menu)
        layout.addWidget(self.volume_button)
        self.versions_button = button("Versões", self.open_versions, kind="quiet", icon="history")
        layout.addWidget(self.versions_button)
        return self.transport

    # ── Carga ─────────────────────────────────────────────────────────────

    def load(self, detail: SessionDetail) -> None:
        self._reset()
        row = detail.row
        self.key = key = (row.source_type, row.source_id)
        self.version = detail.revision
        self.table.editable = row.status in ENDED
        self._fill(detail)
        self.transport.show()
        self.audio_info.setText("Verificando o áudio…")
        self.tasks.submit(
            lambda: _load_media(key, row.title),
            lambda data: self._media_ready(key, *data),
            lambda exc: self.audio_info.setText(str(exc)),
        )

    def show_live(self, segments) -> None:
        """Falas que chegam durante a transcrição, só para leitura."""
        self._reset()
        self.table.editable = False
        self.transport.hide()
        for ev in segments:
            self.append_live(ev)

    def append_live(self, ev) -> None:
        self.table.append(ev.start, ev.speaker, ev.text.strip())

    def clear(self) -> None:
        self._reset()
        self.transport.hide()

    def _reset(self) -> None:
        self._autosave.stop()
        self._clock.stop()
        if self.player:
            self.player.pause()
        self.player = None
        self.key = None
        self.detail = None
        self.segments = []
        self.pending = {}
        self.versions = []
        self.table.fill([])
        self.versions_button.hide()
        self._show_player(False)
        self.audio_info.clear()
        self.status.emit("")

    def _fill(self, detail: SessionDetail) -> None:
        self.detail = detail
        self.segments = detail.segments
        self.table.fill(self.segments)
        end = max((s.end_sec for s in self.segments), default=0)
        self.seek.setRange(0, int(1000 * max(detail.row.duration_sec or 0, end)))
        self._show_clock(0)
        if self.find_bar.isVisibleTo(self):
            self._find_changed()

    def _media_ready(self, key, versions, paths) -> None:
        if key != self.key:
            return
        # Uma gravação feita enquanto a leitura corria já trouxe versões mais novas.
        if versions[0][0] >= self.version:
            self._set_versions(versions)
        if not paths:
            self.audio_info.setText(
                "O arquivo original não foi encontrado. O texto continua disponível."
                if key[0] == "batch"
                else "Sem áudio gravado. O texto continua disponível."
            )
            return
        self.audio_info.clear()
        self.player = Player(paths)
        self._show_player(True)
        self.volume_menu.clear()
        for name in paths:
            self.volume_menu.addAction(self._volume(name, self.player))

    def _show_player(self, visible: bool) -> None:
        for widget in (self.play_button, self.seek, self.clock, self.volume_button):
            widget.setVisible(visible)
        self.audio_info.setVisible(not visible)

    def _set_versions(self, versions) -> None:
        self.versions = versions
        self.versions_button.setVisible(len(versions) > 1)

    def _volume(self, name: str, player: Player) -> QWidgetAction:
        """Cada faixa tem volume próprio. Vale só para a reprodução."""
        box = QWidget()
        line = QHBoxLayout(box)
        line.setContentsMargins(12, 6, 12, 6)
        audible = QCheckBox(TRACK_NAMES[name])
        audible.setChecked(True)
        audible.setMinimumWidth(120)
        volume = QSlider(Qt.Orientation.Horizontal)
        volume.setRange(0, 100)
        volume.setValue(100)
        volume.setFixedWidth(140)
        volume.setAccessibleName(f"Volume de {TRACK_NAMES[name]}")

        def change(_=None) -> None:
            player.gains[name] = volume.value() / 100 if audible.isChecked() else 0

        audible.toggled.connect(change)
        volume.valueChanged.connect(change)
        line.addWidget(audible)
        line.addWidget(volume)
        action = QWidgetAction(self.volume_menu)
        action.setDefaultWidget(box)
        return action

    # ── Reprodução ────────────────────────────────────────────────────────

    def toggle(self) -> None:
        if not self.player:
            return
        if self.player.playing:
            self.player.pause()
        else:
            self._play()

    def _play(self, position: float | None = None) -> None:
        self.player.play(position)
        self._clock.start()

    def _play_row(self, row: int) -> None:
        if self.player and row < len(self.segments):
            self._play(self.segments[row].start_sec)

    def _row_at(self, seconds: float) -> int:
        """Última fala iniciada. Nas pausas o grifo fica nela em vez de piscar."""
        return bisect_right(self.segments, seconds, key=lambda s: s.start_sec) - 1

    def go_to(self, seconds: float) -> None:
        """Leva ao trecho e posiciona o áudio nele, sem começar a tocar."""
        if not self.segments:
            return
        row = max(0, self._row_at(seconds))
        self.table.setCurrentCell(row, TEXT)
        self.table.scrollToItem(self.table.item(row, TEXT), self.table.ScrollHint.PositionAtCenter)
        if self.player and not self.player.playing:
            self.player.position = seconds
            self._show_clock(seconds)

    def _seek_action(self, _action) -> None:
        if not self.seek.isSliderDown():
            self.seek.setValue(self.seek.sliderPosition())
            self._jump()

    def _jump(self) -> None:
        if not self.player:
            return
        position = self.seek.value() / 1000
        if self.player.playing:
            self._play(position)
        else:
            self.player.position = position
            self._show_clock(position)

    def _show_clock(self, position: float) -> None:
        self.clock.setText(f"{duration(position)} / {duration(self.seek.maximum() / 1000)}")
        if not self.seek.isSliderDown():
            self.seek.setValue(int(position * 1000))

    def _tick(self) -> None:
        if not self.player:
            self._clock.stop()
            return
        playing = self.player.playing
        position = self.player.position
        self._show_clock(position)
        self.play_button.setText("Pausar" if playing else "Ouvir")
        if self.play_button.property("iconName") != ("pause" if playing else "play"):
            theme.set_icon(self.play_button, "pause" if playing else "play")
        if playing and not self.table.is_editing():
            self.table.set_playing(self._row_at(position))
        if not playing:
            self._clock.stop()
            self.table.set_playing(-1)
            if self.player.error:
                self.status.emit(self.player.error)

    # ── Localizar ─────────────────────────────────────────────────────────

    def search(self, text: str) -> None:
        """Abre a busca já preenchida, como ao chegar por um resultado da biblioteca."""
        self.find_bar.show()
        if self.find.text() == text:
            self._find_changed()
        else:
            self.find.setText(text)

    def open_find(self) -> None:
        self.search(self.find.text())
        self.find.setFocus()
        self.find.selectAll()

    def close_find(self) -> None:
        self.find.clear()
        self.find_bar.hide()
        self.table.set_terms([])

    def _hits(self) -> list[int]:
        """Linhas com algum dos termos. O traço na tela usa a mesma dobra de acentos."""
        hits = []
        for row in range(self.table.rowCount()):
            text = fold(f"{self.table.text(row, SPEAKER)}\n{self.table.text(row, TEXT)}")
            if any(term in text for term in self.table.terms):
                hits.append(row)
        return hits

    def _find_changed(self) -> None:
        self.table.set_terms([w for w in fold(self.find.text()).replace('"', " ").split() if w])
        hits = self._hits()
        if not self.table.terms:
            self.find_count.setText("")
        elif hits:
            self._show_hit(hits, 0)
        else:
            self.find_count.setText("Nada encontrado")

    def _show_hit(self, hits: list[int], position: int) -> None:
        row = hits[position]
        self.table.setCurrentCell(row, TEXT)
        self.table.scrollToItem(self.table.item(row, TEXT))
        self.find_count.setText(f"{position + 1} de {len(hits)}")

    def _step(self, forward: bool) -> None:
        if not self.table.terms or not (hits := self._hits()):
            return
        row = self.table.currentRow()
        if forward:
            position = next((i for i, hit in enumerate(hits) if hit > row), 0)
        else:
            before = [i for i, hit in enumerate(hits) if hit < row]
            position = before[-1] if before else len(hits) - 1
        self._show_hit(hits, position)

    def next_match(self) -> None:
        self._step(True)

    def previous_match(self) -> None:
        self._step(False)

    # ── Edição ────────────────────────────────────────────────────────────

    def copy_text(self) -> None:
        text = " ".join(self.table.text(row).strip() for row in range(self.table.rowCount()))
        QApplication.clipboard().setText(text)

    def rename_speaker(self) -> None:
        """Renomeia o falante em toda a sessão, ou dá nome à fala selecionada."""
        row = self.table.currentRow()
        if row < 0:
            QMessageBox.information(self, "Nomear falante", "Selecione uma fala primeiro.")
            return
        old = self.table.text(row, SPEAKER).strip()
        rows = range(self.table.rowCount())
        same = [i for i in rows if self.table.text(i, SPEAKER).strip() == old] if old else [row]
        count = f"{len(same)} falas" if len(same) > 1 else "1 fala"
        new, ok = QInputDialog.getText(
            self, "Nomear falante", f"Nome de quem fala ({count}):", text=old
        )
        if not ok or not new.strip():
            return
        for i in same:
            self.table.item(i, SPEAKER).setText(new.strip())
        self.table.show_speakers()

    def _edited(self, item) -> None:
        row = item.row()
        self.pending[self.segments[row].idx] = (
            self.table.text(row, TEXT),
            self.table.text(row, SPEAKER),
        )
        self.table.resizeRowToContents(row)
        self.status.emit("Alterações pendentes")
        self._autosave.start()

    def busy(self) -> bool:
        self.table.delegate.finish()
        return bool(self.pending or self.saving)

    def leave(self, then: Callable[[], object], stay: Callable[[], object] | None = None) -> None:
        """Executa *then* com tudo salvo. Se a pessoa desistir após uma falha, *stay*."""
        if self.player:
            self.player.pause()
        if not self.busy():
            then()
            return
        self._then, self._stay = then, stay
        self.save()

    def save(self, *, restore: int | None = None) -> None:
        if self.saving:
            return
        self._autosave.stop()
        if not self.pending and restore is None:
            return
        edits, self.pending = self.pending, {}
        self.saving = True
        self.status.emit("Salvando…")
        self.table.setEnabled(restore is None)
        key, expected = self.key, self.version

        def failed(exc: BaseException) -> None:
            self.pending = {**edits, **self.pending}
            self._save_failed(exc)

        self.tasks.submit(lambda: _write(key, edits, expected, restore), self._save_done, failed)

    def _save_done(self, data) -> None:
        self.version, versions, detail = data
        self.saving = False
        self.table.setEnabled(True)
        self._set_versions(versions)
        if detail:
            self._fill(detail)
        self.status.emit("Salvo")
        self.saved.emit(self.version)
        if self.pending:
            self.save()
        else:
            self._continue()

    def _continue(self) -> None:
        then, self._then, self._stay = self._then, None, None
        if then:
            then()

    def _save_failed(self, exc: BaseException) -> None:
        self.table.setEnabled(True)
        self.saving = False
        self.status.emit("Alterações não salvas")
        retry = QMessageBox.StandardButton.Retry
        discard = QMessageBox.StandardButton.Discard
        cancel = QMessageBox.StandardButton.Cancel
        choice = QMessageBox.warning(
            self,
            "Não foi possível salvar",
            f"{exc}\n\nTente de novo ou descarte as alterações desta sessão.",
            retry | discard | cancel,
            retry,
        )
        if choice == retry:
            self.save()
        elif choice == discard:
            self.pending.clear()
            if self._then:
                self._continue()
            else:
                self.reload_requested.emit()
        else:
            stay, self._then, self._stay = self._stay, None, None
            if stay:
                stay()

    def open_versions(self) -> None:
        if self.busy():
            # A comparação precisa da versão que está sendo gravada.
            self._then, self._stay = self.open_versions, None
            self.save()
            return
        dialog = VersionsDialog(self.key, self.version, self.versions, self)
        accepted = dialog.exec() == VersionsDialog.DialogCode.Accepted
        dialog.deleteLater()
        if accepted and dialog.chosen is not None and dialog.chosen != self.version:
            self.save(restore=dialog.chosen)
