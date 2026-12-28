from pathlib import Path

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from app.core.events import JobStatus, JobStatusEvent, ProgressEvent, SegmentEvent
from app.transcription.schemas import TranscriptionParams
from app.ui.pages import library
from app.ui.pages.library import LibraryPage
from app.ui.widgets.session_list import key_of
from app.workers.job_queue import JobQueue

from .conftest import add_file, wait_for

YES = QMessageBox.StandardButton.Yes


@pytest.fixture()
def page(data):
    # Sem worker: cada teste entrega os eventos na ordem que quiser.
    widget = LibraryPage(JobQueue(), TranscriptionParams)
    widget.messages = []
    widget.notify.connect(lambda *args: widget.messages.append(args))
    widget.resize(1000, 700)
    widget.show()
    wait_for(lambda: widget._loaded)
    yield widget
    widget.shutdown()
    widget.close()


def names(page):
    return [Path(row.title).name for row in page.list.sessions.rows]


def status(page, sid, value, error=None):
    page.on_status(JobStatusEvent(sid, value, error))


def test_file_goes_from_queue_to_saved_session_in_one_list(data, page):
    assert page._stack.currentIndex() == 1  # convite da tela vazia
    page.add_files(["/m/aula.mp4"])
    wait_for(lambda: names(page) == ["aula.mp4"])
    (sid,) = page.jobs
    assert page.key == ("batch", sid) and page._stack.currentIndex() == 0
    status(page, sid, JobStatus.RUNNING)
    page.on_progress(ProgressEvent(sid, "transcribing", 0.43))
    page.on_segment(SegmentEvent(sid, 0, 0, 1, "bom dia"))
    row = page.list.sessions.rows[0]
    assert page.list.sessions.caption(row) == "Transcrevendo, 43%"
    assert page.view.progress.value() == 43
    assert page.view.editor.table.text(0) == "bom dia"
    assert not page.view.export_button.isEnabled()
    add_file(data, sid, "/m/aula.mp4", ["bom dia", "turma"])
    status(page, sid, JobStatus.COMPLETED)
    wait_for(lambda: page.view.detail is not None)
    wait_for(lambda: [r.status for r in page.list.sessions.rows] == ["completed"])
    assert page.view.editor.table.rowCount() == 2 and page.view.export_button.isEnabled()
    assert page.key == key_of(page.list.currentIndex().data(library.ROW))


def test_cancel_waiting_and_running_files(page):
    page.add_files(["/m/a.mp4", "/m/b.mp4"])
    wait_for(lambda: len(names(page)) == 2)
    first, second = page.jobs
    page.queue.pop(timeout=0)
    page.queue.get(first).status = JobStatus.RUNNING
    status(page, first, JobStatus.RUNNING)
    page._cancel(page.jobs[second])
    wait_for(lambda: names(page) == ["a.mp4"])
    assert page.queue.pop(timeout=0) is None
    page.cancel_current()
    assert page.queue.get(first).is_cancelled()
    # Um RUNNING atrasado não pode desfazer o cancelamento na tela.
    status(page, first, JobStatus.RUNNING)
    assert page.jobs[first].caption == "Cancelando"
    assert not page.view.cancel_button.isEnabled()


def test_failure_is_shown_even_with_another_session_open(data, page):
    add_file(data, "x", "/m/x.wav")
    page.add_files(["/m/quebrado.mp4"])
    (sid,) = page.jobs
    page.open(("batch", "x"))
    wait_for(lambda: page.view.detail is not None)
    status(page, sid, JobStatus.FAILED, "Este arquivo não tem faixa de áudio.")
    text, error, action, _ = page.messages[-1]
    assert error and action == "Abrir"
    assert "quebrado.mp4" in text and "faixa de áudio" in text
    assert page.key == ("batch", "x")


def test_retry_replaces_the_failed_attempt(data, page, tmp_path):
    media = tmp_path / "fala.wav"
    add_file(data, "velha", media, (), "failed", "Memória insuficiente.")
    page.refresh()
    page.open(("batch", "velha"))
    wait_for(lambda: page.view.detail is not None)
    assert page.view.problem.text() == "Memória insuficiente."
    page.view.retry_button.click()
    assert "não está mais" in page.messages[-1][0] and not page.jobs
    media.write_bytes(b"x")
    page.view.retry_button.click()
    (sid,) = page.jobs
    wait_for(
        lambda: not data.execute("SELECT 1 FROM transcription_jobs WHERE id='velha'").fetchone()
    )
    wait_for(lambda: [r.source_id for r in page.list.sessions.rows] == [sid])


def test_deleting_does_not_close_the_session_opened_meanwhile(data, page, monkeypatch):
    add_file(data, "x", "/m/x.wav")
    add_file(data, "y", "/m/y.wav")
    page.refresh()
    page.open(("batch", "x"))
    wait_for(lambda: page.view.detail is not None)
    monkeypatch.setattr(QMessageBox, "question", lambda *_: YES)
    page.delete_current()
    page.open(("batch", "y"))
    wait_for(lambda: names(page) == ["y.wav"])
    wait_for(lambda: page.view.detail is not None)
    assert page.key == ("batch", "y") and page.view.detail.row.source_id == "y"


def test_refresh_keeps_the_open_session_selected(data, page):
    for name in "abc":
        add_file(data, name, f"/m/{name}.wav")
    page.refresh()
    page.open(("batch", "b"))
    wait_for(lambda: page.view.detail is not None)
    opened = []
    page.list.opened.connect(opened.append)
    add_file(data, "d", "/m/d.wav")
    page.refresh()
    wait_for(lambda: len(names(page)) == 4)
    assert key_of(page.list.currentIndex().data(library.ROW)) == ("batch", "b")
    assert opened == []


def test_search_filter_and_more_than_one_page(data, page, monkeypatch):
    monkeypatch.setattr(library, "PAGE_SIZE", 2)
    page._limit = 2
    for name in ("aula 1", "aula 2", "podcast"):
        add_file(data, name, f"/m/{name}.wav")
    page.refresh()
    wait_for(lambda: len(names(page)) == 2 and page.more.isVisible())
    page.more.click()
    wait_for(lambda: len(names(page)) == 3 and not page.more.isVisible())
    page.search.setText("aul")
    wait_for(lambda: sorted(names(page)) == ["aula 1.wav", "aula 2.wav"])
    page.search.setText("zzz")
    wait_for(lambda: "Nada encontrado" in page.list_message.text())
    page.search.clear()
    page._filters.button(2).click()
    wait_for(lambda: names(page) == [] and page.list_message.isVisible())
    assert page._stack.currentIndex() == 0


def test_database_error_is_visible(page, monkeypatch):
    import sqlite3

    def broken(*_):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(library, "_fetch", broken)
    page.refresh()
    wait_for(lambda: "Não foi possível abrir a biblioteca" in page.list_message.text())


def test_export_writes_chosen_formats_with_the_last_edit(data, page, monkeypatch, tmp_path):
    from app.ui.widgets.export_dialog import ExportDialog

    add_file(data, "a", "/m/Aula <b>1.wav")
    page.refresh()
    page.open(("batch", "a"))
    wait_for(lambda: page.view.detail is not None)
    page.view.editor.table.item(0, 2).setText("boa noite")
    monkeypatch.setattr(ExportDialog, "_last_folder", tmp_path / "saida")
    monkeypatch.setattr(ExportDialog, "_last_formats", ("txt", "srt"))

    def accept(dialog):
        dialog.run()
        wait_for(lambda: bool(dialog.saved))
        return ExportDialog.DialogCode.Accepted

    monkeypatch.setattr(ExportDialog, "exec", accept)
    page.view.export_button.click()
    wait_for(lambda: bool(page.messages))
    files = sorted(p.name for p in (tmp_path / "saida").iterdir())
    assert files == ["Aula <b>1.srt", "Aula <b>1.txt"]
    assert "boa noite" in next((tmp_path / "saida").glob("*.txt")).read_text(encoding="utf-8")
    assert page.messages[-1][2] == "Abrir pasta"


def test_closing_while_a_session_loads_is_quiet(data, page, monkeypatch):
    """O retorno tardio chamava a verificação de insights com o laço já parado."""
    import sys

    add_file(data, "a", "/m/a.wav")
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *args: errors.append(args))
    page.open(("batch", "a"))
    page.shutdown()
    QTest.qWait(200)
    assert errors == [] and page.view.detail is None
