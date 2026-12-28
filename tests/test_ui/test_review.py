from contextlib import closing

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from app.database.library import media_paths
from app.database.session_service import SessionService
from app.ui.pages.library import LibraryPage
from app.ui.widgets.speech_table import SPEAKER, TEXT, matches
from app.workers.job_queue import JobQueue

from .conftest import add_file, wait_for

DEMO = ("realtime", "demo")
YES = QMessageBox.StandardButton.Yes
CANCEL = QMessageBox.StandardButton.Cancel


@pytest.fixture()
def page(data):
    from app.transcription.schemas import TranscriptionParams

    widget = LibraryPage(JobQueue(), TranscriptionParams)
    widget.resize(1000, 700)
    widget.show()
    yield widget
    widget.shutdown()
    widget.close()


def open_session(page, key):
    page.open(key)
    wait_for(lambda: page.view.detail is not None and page.key == key)
    wait_for(lambda: bool(page.view.editor.versions))


def stored(kind, sid):
    with closing(SessionService()) as svc:
        return svc.get_session_detail(kind, sid)


def test_edit_versions_stale_notice_and_audio_removal(meeting, page, monkeypatch):
    calls = []
    page.view.insights.generate_requested.connect(lambda *args: calls.append(args))
    open_session(page, DEMO)
    editor, insights = page.view.editor, page.view.insights
    assert editor.player is not None
    wait_for(lambda: insights._stack.currentIndex() == insights._STATE_READY)
    editor.table.item(1, TEXT).setText("sexta")
    editor.table.item(1, SPEAKER).setText("Ana")
    editor.save()
    wait_for(lambda: editor.version == 1)
    assert "desatualizada" in insights.notice.text()
    segment = stored(*DEMO).segments[1]
    assert (segment.text, segment.speaker) == ("sexta", "Ana")

    page.change_audio(remove=False)
    wait_for(lambda: page.view.detail.protected)
    monkeypatch.setattr(QMessageBox, "question", lambda *_: CANCEL)
    page.change_audio(remove=True)
    assert len(media_paths(meeting, "demo")) == 2
    monkeypatch.setattr(QMessageBox, "question", lambda *_: YES)
    page.change_audio(remove=True)
    wait_for(lambda: page.view.detail.audio_count == 0)
    wait_for(lambda: bool(editor.versions))
    assert not editor.play_button.isVisible()

    editor.save(restore=0)
    wait_for(lambda: editor.version == 2)
    assert editor.table.text(1) == "quinta"
    assert calls == []


def test_leaving_a_session_waits_for_the_edit(meeting, page):
    add_file(meeting, "b", "/a/outro.wav")
    page.refresh()
    open_session(page, DEMO)
    table = page.view.editor.table
    table.setCurrentCell(1, TEXT)
    table.editItem(table.item(1, TEXT))
    field = table.delegate.editor
    field.selectAll()
    QTest.keyClicks(field, "sexta")
    # Sem sair do campo: trocar de sessão precisa confirmar o que está sendo digitado.
    page.open(("batch", "b"))
    wait_for(lambda: page.key == ("batch", "b"))
    assert stored(*DEMO).segments[1].text == "sexta"


def test_failed_save_can_keep_the_session_open(meeting, page, monkeypatch):
    from app.ui.widgets import speech_editor

    add_file(meeting, "b", "/a/outro.wav")
    page.refresh()
    open_session(page, DEMO)

    def fail(*_):
        raise OSError("disco cheio")

    monkeypatch.setattr(speech_editor, "_write", fail)
    monkeypatch.setattr(QMessageBox, "warning", lambda *_: CANCEL)
    editor = page.view.editor
    editor.table.item(0, TEXT).setText("rascunho")
    page.open(("batch", "b"))
    wait_for(lambda: page._loading is None)
    assert page.key == DEMO and editor.table.text(0) == "rascunho"
    assert editor.pending
    page.open(("batch", "b"))
    monkeypatch.setattr(QMessageBox, "warning", lambda *_: QMessageBox.StandardButton.Discard)
    wait_for(lambda: page.key == ("batch", "b"))


def test_enter_confirms_and_escape_discards(meeting, page):
    open_session(page, DEMO)
    table = page.view.editor.table
    table.setFocus()
    table.setCurrentCell(0, TEXT)
    QTest.keyClick(table, Qt.Key.Key_Return)
    field = table.delegate.editor
    field.selectAll()
    QTest.keyClicks(field, "Encontro")
    QTest.keyClick(field, Qt.Key.Key_Return)
    assert table.text(0) == "Encontro" and not table.is_editing()
    table.editItem(table.item(0, TEXT))
    QTest.keyClicks(table.delegate.editor, " apagado")
    QTest.keyClick(table.delegate.editor, Qt.Key.Key_Escape)
    assert table.text(0) == "Encontro"
    page.view.editor.save()
    wait_for(lambda: page.view.editor.version == 1)


def test_find_reaches_every_match_and_reports_none(data, page):
    add_file(data, "a", "/a/a.wav", ["A reunião", "nada", "outra REUNIAO", "fim"])
    page.refresh()
    open_session(page, ("batch", "a"))
    editor = page.view.editor
    editor.search("reuniao")
    assert editor.table.currentRow() == 0 and editor.find_count.text() == "1 de 2"
    editor.next_match()
    assert editor.table.currentRow() == 2
    editor.next_match()
    assert editor.table.currentRow() == 0
    editor.previous_match()
    assert editor.find_count.text() == "2 de 2"
    editor.search("inexistente")
    assert editor.find_count.text() == "Nada encontrado"
    editor.next_match()


@pytest.mark.parametrize(
    "text,terms,found",
    [
        ("Reunião, reunião", ["reuniao"], ["Reunião", "reunião"]),
        ("açãõ e ação", ["acao"], ["açãõ"[:4], "ação"]),
        ("sem nada", ["x"], []),
        ("texto", [], []),
    ],
)
def test_marks_cover_the_original_letters(text, terms, found):
    assert [text[a:b] for a, b in matches(text, terms)] == found


def test_rename_speaker_everywhere_or_only_here(data, page, monkeypatch):
    from PySide6.QtWidgets import QInputDialog

    add_file(data, "a", "/a/a.wav", ["um", "dois", "três"])
    page.refresh()
    open_session(page, ("batch", "a"))
    editor = page.view.editor
    assert editor.table.isColumnHidden(SPEAKER)
    monkeypatch.setattr(QInputDialog, "getText", lambda *_, **__: ("Ana", True))
    for row in (0, 2):
        editor.table.setCurrentCell(row, TEXT)
        editor.rename_speaker()
    assert [editor.table.text(i, SPEAKER) for i in range(3)] == ["Ana", "", "Ana"]
    assert not editor.table.isColumnHidden(SPEAKER)
    monkeypatch.setattr(QInputDialog, "getText", lambda *_, **__: ("Bia", True))
    editor.rename_speaker()
    assert [editor.table.text(i, SPEAKER) for i in range(3)] == ["Bia", "", "Bia"]
    editor.save()
    wait_for(lambda: editor.version == 1)


def test_versions_dialog_shows_only_what_changed(meeting, page):
    from app.ui.widgets.versions import VersionsDialog

    open_session(page, DEMO)
    editor = page.view.editor
    editor.table.item(1, TEXT).setText("<b>sexta</b>")
    editor.save()
    wait_for(lambda: editor.version == 1)
    dialog = VersionsDialog(editor.key, 1, editor.versions, page)
    wait_for(lambda: "quinta" in dialog.view.toPlainText())
    assert "<b>sexta</b>" in dialog.view.toPlainText()
    assert "Reunião" not in dialog.view.toPlainText()
    dialog.restore.click()
    assert dialog.chosen == 0


def test_highlight_stays_on_the_last_speech_during_pauses(data, page):
    add_file(data, "a", "/a/a.wav", ["um", "dois", "três"])
    data.execute("UPDATE segments SET start_sec=start_sec*10+1, end_sec=start_sec*10+3")
    page.refresh()
    open_session(page, ("batch", "a"))
    rows = [page.view.editor._row_at(t) for t in (0, 1, 2, 8, 11, 500)]
    assert rows == [-1, 0, 0, 0, 1, 2]
