"""Testes para InsightsPanel (sem dependência de pytest-qt)."""

from __future__ import annotations

import sys

import pytest

# QApplication precisa existir antes de criar QWidgets
from PySide6.QtWidgets import QApplication

from app.core.events import InsightProgressEvent, InsightsReadyEvent
from app.ui.widgets.insights_panel import InsightsPanel

_STATE_IDLE = InsightsPanel._STATE_IDLE
_STATE_PROCESSING = InsightsPanel._STATE_PROCESSING
_STATE_READY = InsightsPanel._STATE_READY


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv[:1])
    yield app


@pytest.fixture()
def panel(qapp) -> InsightsPanel:
    p = InsightsPanel()
    p.show()
    return p


# ── Estado inicial ────────────────────────────────────────────────────────────


def test_initial_state_is_idle(panel: InsightsPanel) -> None:
    assert panel._stack.currentIndex() == _STATE_IDLE


def test_initial_generate_button_disabled(panel: InsightsPanel) -> None:
    assert not panel._btn_gerar.isEnabled()


# ── clear() ───────────────────────────────────────────────────────────────────


def test_clear_resets_to_idle(panel: InsightsPanel) -> None:
    panel._session_id = "s1"
    panel._source_type = "batch"
    panel._stack.setCurrentIndex(_STATE_READY)
    panel.clear()
    assert panel._stack.currentIndex() == _STATE_IDLE
    assert panel._session_id is None


def test_clear_disables_generate_button(panel: InsightsPanel) -> None:
    panel._btn_gerar.setEnabled(True)
    panel.clear()
    assert not panel._btn_gerar.isEnabled()


# ── apply_progress() ─────────────────────────────────────────────────────────


def test_apply_progress_switches_to_processing(panel: InsightsPanel) -> None:
    panel._session_id = "sess-42"
    ev = InsightProgressEvent(
        session_id="sess-42",
        source_type="batch",
        stage="chunking",
        progress=0.1,
        message="Dividindo…",
    )
    panel.apply_progress(ev)
    assert panel._stack.currentIndex() == _STATE_PROCESSING


def test_apply_progress_updates_bar(panel: InsightsPanel) -> None:
    panel._session_id = "sess-42"
    ev = InsightProgressEvent(
        session_id="sess-42",
        source_type="batch",
        stage="summarizing_chunks",
        progress=0.5,
    )
    panel.apply_progress(ev)
    assert panel._progress_bar.value() == 50


def test_apply_progress_ignored_for_other_session(panel: InsightsPanel) -> None:
    panel._session_id = "sess-A"
    panel._stack.setCurrentIndex(_STATE_IDLE)
    ev = InsightProgressEvent(
        session_id="sess-B",
        source_type="batch",
        stage="chunking",
        progress=0.9,
    )
    panel.apply_progress(ev)
    assert panel._stack.currentIndex() == _STATE_IDLE  # não mudou


# ── apply_error() ─────────────────────────────────────────────────────────────


def test_apply_error_returns_to_idle(panel: InsightsPanel) -> None:
    panel._session_id = "sess-err"
    panel._stack.setCurrentIndex(_STATE_PROCESSING)
    panel.apply_error("sess-err", "OllamaError: timeout")
    assert panel._stack.currentIndex() == _STATE_IDLE


def test_apply_error_re_enables_button(panel: InsightsPanel) -> None:
    panel._session_id = "sess-err"
    panel._btn_gerar.setEnabled(False)
    panel.apply_error("sess-err", "falha")
    assert panel._btn_gerar.isEnabled()


def test_apply_error_ignored_for_other_session(panel: InsightsPanel) -> None:
    panel._session_id = "sess-A"
    panel._stack.setCurrentIndex(_STATE_PROCESSING)
    panel.apply_error("sess-B", "falha")
    assert panel._stack.currentIndex() == _STATE_PROCESSING  # não mudou


# ── apply_ready() ─────────────────────────────────────────────────────────────


def test_apply_ready_ignored_for_other_session(panel: InsightsPanel) -> None:
    panel._session_id = "sess-A"
    panel._stack.setCurrentIndex(_STATE_PROCESSING)
    ev = InsightsReadyEvent(session_id="sess-B", source_type="batch")
    panel.apply_ready(ev)
    assert panel._stack.currentIndex() == _STATE_PROCESSING


# ── generate_requested signal ─────────────────────────────────────────────────


def test_gerar_button_emits_signal(panel: InsightsPanel, qapp) -> None:
    received: list[tuple[str, str]] = []
    panel.generate_requested.connect(lambda s, t: received.append((s, t)))
    panel._session_id = "sess-emit"
    panel._source_type = "batch"
    panel._btn_gerar.setEnabled(True)
    panel._btn_gerar.click()
    assert received == [("sess-emit", "batch")]
    assert panel._stack.currentIndex() == _STATE_PROCESSING


def test_gerar_button_no_session_does_nothing(panel: InsightsPanel) -> None:
    received: list = []
    panel.generate_requested.connect(lambda s, t: received.append((s, t)))
    panel._session_id = None
    panel._source_type = None
    panel._btn_gerar.setEnabled(True)
    panel._btn_gerar.click()
    assert received == []


# ── load_session com DB vazio (sem mock — usa get_connection()) ───────────────


def test_load_session_no_db_goes_idle(panel: InsightsPanel, tmp_path) -> None:
    """Quando não há insights no DB, o painel deve ficar idle com botão habilitado.

    Após o refactor, ``load_session`` emite ``check_db_requested`` e aguarda
    ``apply_check_result(session_id, has_insights=False)`` para liberar o botão.
    """
    import os

    # Aponta para DB temporário (sem dados)
    os.environ["TRANSCREVEAI_DATABASE_PATH"] = str(tmp_path / "test.sqlite3")
    try:
        from importlib import reload

        import app.core.config as cfg_mod

        reload(cfg_mod)
        panel.load_session("sess-novo", "batch")
        # Simula a resposta assíncrona do SemanticWorker (DB vazio → False)
        panel.apply_check_result("sess-novo", False)
        assert panel._stack.currentIndex() == _STATE_IDLE
        assert panel._btn_gerar.isEnabled()
    finally:
        os.environ.pop("TRANSCREVEAI_DATABASE_PATH", None)
        reload(cfg_mod)


def test_check_and_error_ignore_other_origin(panel):
    panel.load_session("igual", "batch")
    panel.apply_check_result("igual", False, "realtime")
    assert not panel._btn_gerar.isEnabled()
    panel.apply_error("igual", "falha externa", "realtime")
    assert "falha externa" not in panel._lbl_idle.text()
    panel.apply_check_result("igual", False, "batch")
    assert panel._btn_gerar.isEnabled()


def test_destination_names_the_real_provider(panel, monkeypatch):
    """Antes o painel dizia "IA local" mesmo quando o texto ia para o Google."""
    from app.core import config

    cloud = config.Settings(_env_file=None, llm_provider="gemini", gemini_model="gemini-x")
    monkeypatch.setattr(config, "_settings", cloud)
    panel.update_destination()
    assert "Google" in panel.destination.text()
    local = config.Settings(_env_file=None, llm_provider="ollama")
    monkeypatch.setattr(config, "_settings", local)
    panel.update_destination()
    assert "neste computador" in panel.destination.text()


def test_summary_formats_markdown_without_html_or_images(qapp):
    from app.ui.widgets.insights_panel import _summary_html

    html = _summary_html("**forte** <b onclick=x>cru</b> ![foto](http://exemplo/x.png)")
    assert "font-weight:600" in html
    assert "<img" not in html and "http://exemplo" not in html
    assert "&lt;b onclick" in html


def test_saving_to_an_unwritable_place_is_reported(panel, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QFileDialog

    monkeypatch.setattr(panel, "_read", lambda: ("resumo", [], [], 0, 0))
    target = tmp_path / "nao-existe" / "insights.md"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), "Markdown (*.md)"))
    panel._session_id, panel._source_type = "s", "batch"
    panel._ao_exportar("file")
    assert "Não foi possível salvar" in panel.notice.text()
