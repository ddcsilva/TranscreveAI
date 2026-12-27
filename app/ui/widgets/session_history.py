"""Widget de histórico de sessões (batch + realtime) com busca FTS5."""

from __future__ import annotations

from contextlib import closing
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from typing import Any

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QObject,
    Qt,
    QThread,
    Signal,
    Slot,
)
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSplitter,
    QTableView,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.core.config import get_settings
from app.core.logging import get_logger
from app.database.connection import get_connection
from app.database.library import remove_audio
from app.database.session_service import SessionDetail, SessionRow, SessionService
from app.ui.tasks import Tasks
from app.ui.widgets.insights_panel import InsightsPanel
from app.ui.widgets.review import ReviewDialog
from app.workers.semantic_worker import SemanticWorker

log = get_logger(__name__)

_COLUNAS = ["Título", "Tipo", "Modelo / serviço", "Idioma", "Duração", "Data"]
_FORMATOS = ("txt", "md", "json", "srt", "vtt")


# ── Model ─────────────────────────────────────────────────────────────────────


class _SessionTableModel(QAbstractTableModel):
    def __init__(self, rows: list[SessionRow] | None = None) -> None:
        super().__init__()
        self._rows: list[SessionRow] = rows or []

    def set_rows(self, rows: list[SessionRow]) -> None:
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()

    def row_at(self, index: int) -> SessionRow | None:
        if 0 <= index < len(self._rows):
            return self._rows[index]
        return None

    # ── QAbstractTableModel ───────────────────────────────────────────────

    def rowCount(self, parent: QModelIndex | None = None) -> int:
        return len(self._rows) if parent is None or not parent.isValid() else 0

    def columnCount(self, parent: QModelIndex | None = None) -> int:
        return len(_COLUNAS) if parent is None or not parent.isValid() else 0

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return _COLUNAS[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or role != Qt.ItemDataRole.DisplayRole:
            return None
        row = self._rows[index.row()]
        col = index.column()
        if col == 0:  # Título
            return Path(row.title).name if row.source_type == "batch" else row.title
        if col == 1:  # Tipo
            return "Arquivo" if row.source_type == "batch" else "Tempo Real"
        if col == 2:  # Provider
            return row.provider or "—"
        if col == 3:  # Idioma
            return row.language or "—"
        if col == 4:  # Duração
            if row.duration_sec:
                mins, secs = divmod(int(row.duration_sec), 60)
                return f"{mins}:{secs:02d}"
            return "—"
        if col == 5:  # Data
            dt = row.started_at or ""
            if not dt:
                return "—"
            try:
                instant = datetime.fromisoformat(dt)
            except ValueError:
                return dt
            if instant.tzinfo is None:
                instant = instant.replace(tzinfo=UTC)
            return instant.astimezone().strftime("%d/%m/%Y %H:%M:%S")
        return None


# ── Worker ────────────────────────────────────────────────────────────────────


class _SessionWorker(QObject):
    sessions_loaded = Signal(list)  # list[SessionRow]
    detail_loaded = Signal(object)  # SessionDetail
    reexport_done = Signal(str)  # caminho final exportado
    delete_done = Signal(str, str)  # (source_type, source_id)
    pending = Signal(int)
    error = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._service: SessionService | None = None

    def _svc(self) -> SessionService:
        if self._service is None:
            self._service = SessionService()
        return self._service

    @Slot(str)
    def load_sessions(self, search: str) -> None:
        try:
            term = search.strip() or None
            rows = self._svc().list_sessions(search=term)
            log.debug("session_worker.sessions_loaded", count=len(rows))
            self.sessions_loaded.emit(rows)
        except Exception as exc:  # noqa: BLE001
            log.exception("session_worker.load_sessions.error")
            self.error.emit(str(exc))

    @Slot(str, str)
    def load_detail(self, source_type: str, source_id: str) -> None:
        try:
            detail = self._svc().get_session_detail(source_type, source_id)
            log.debug("session_worker.detail_loaded", source_id=source_id)
            self.detail_loaded.emit(detail)
        except Exception as exc:  # noqa: BLE001
            log.exception("session_worker.load_detail.error")
            self.error.emit(str(exc))

    @Slot(str, str, str, str)
    def do_reexport(self, source_type: str, source_id: str, fmt: str, dest: str) -> None:
        try:
            output = self._svc().reexport(source_type, source_id, fmt, Path(dest))
            log.info("session_worker.reexport.done", dest=dest)
            self.reexport_done.emit(str(output))
        except Exception as exc:  # noqa: BLE001
            log.exception("session_worker.reexport.error")
            self.error.emit(str(exc))

    @Slot(str, str)
    def do_delete(self, source_type: str, source_id: str) -> None:
        try:
            self._svc().delete_session(source_type, source_id)
            log.info("session_worker.delete.done", source_id=source_id)
            self.delete_done.emit(source_type, source_id)
            pending = self._svc().pending_removals()
            if pending:
                self.pending.emit(pending)
        except Exception as exc:  # noqa: BLE001
            log.exception("session_worker.delete.error")
            self.error.emit(str(exc))


# ── Diálogo de formato ────────────────────────────────────────────────────────


def _escolher_formato(parent: QWidget) -> tuple[str, bool]:
    """Diálogo simples para escolher formato de exportação."""
    dlg = QDialog(parent)
    dlg.setWindowTitle("Formato de Exportação")
    layout = QVBoxLayout(dlg)
    layout.addWidget(QLabel("Escolha o formato:"))
    radios: list[tuple[str, QRadioButton]] = []
    for fmt in _FORMATOS:
        rb = QRadioButton(fmt.upper())
        layout.addWidget(rb)
        radios.append((fmt, rb))
    radios[0][1].setChecked(True)
    btns = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
    )
    btns.accepted.connect(dlg.accept)
    btns.rejected.connect(dlg.reject)
    layout.addWidget(btns)
    if dlg.exec() != QDialog.DialogCode.Accepted:
        return "", False
    for fmt, rb in radios:
        if rb.isChecked():
            return fmt, True
    return "", False


# ── Widget principal ──────────────────────────────────────────────────────────


class SessionHistoryWidget(QWidget):
    """Aba de histórico: busca FTS5, lista unificada batch+realtime, re-export."""

    # Sinais internos para despacho thread-safe ao worker
    _load_sessions_req = Signal(str)
    _load_detail_req = Signal(str, str)
    _reexport_req = Signal(str, str, str, str)
    _delete_req = Signal(str, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._current_row: SessionRow | None = None
        self._detail = None
        self._tasks = Tasks(self)
        self._setup_worker()
        self._setup_semantic_worker()
        self._build_ui()
        # Carga inicial (depois que a thread começa)
        self._trigger_load("")

    # ── Setup do worker thread ────────────────────────────────────────────

    def _setup_worker(self) -> None:
        self._thread = QThread()  # sem parent — ciclo de vida gerenciado explicitamente
        self._worker = _SessionWorker()
        self._worker.moveToThread(self._thread)

        # UI → worker (queued, cross-thread)
        self._load_sessions_req.connect(self._worker.load_sessions)
        self._load_detail_req.connect(self._worker.load_detail)
        self._reexport_req.connect(self._worker.do_reexport)
        self._delete_req.connect(self._worker.do_delete)

        # worker → UI (queued, cross-thread)
        self._worker.sessions_loaded.connect(self._ao_sessions_carregadas)
        self._worker.detail_loaded.connect(self._ao_detalhe_carregado)
        self._worker.reexport_done.connect(self._ao_reexport_feito)
        self._worker.delete_done.connect(self._ao_exclusao_feita)
        self._worker.error.connect(self._ao_erro)
        self._worker.pending.connect(self._show_pending)

        self._thread.start()

        # Garante cleanup quando a aplicação encerrar (funciona mesmo sem closeEvent)
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._cleanup_thread)

    # ── Setup do SemanticWorker ───────────────────────────────────────────

    def _setup_semantic_worker(self) -> None:
        self._semantic_worker = SemanticWorker(self)

    # ── Construção da UI ──────────────────────────────────────────────────

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(6)
        layout.setContentsMargins(8, 8, 8, 8)

        # Barra de busca
        barra = QHBoxLayout()
        self._busca = QLineEdit()
        self._busca.setPlaceholderText("🔍  Buscar em transcrições (FTS5)…")
        self._busca.returnPressed.connect(self._ao_buscar)
        btn_buscar = QPushButton("Buscar")
        btn_buscar.clicked.connect(self._ao_buscar)
        btn_atualizar = QPushButton("🔄  Atualizar")
        btn_atualizar.clicked.connect(self.refresh)
        barra.addWidget(self._busca, stretch=3)
        barra.addWidget(btn_buscar)
        barra.addWidget(btn_atualizar)
        layout.addLayout(barra)

        # Splitter: tabela (topo) + painel de detalhe (base)
        splitter = QSplitter(Qt.Orientation.Vertical)

        # Tabela
        self._model = _SessionTableModel()
        self._tabela = QTableView()
        self._tabela.setModel(self._model)
        self._tabela.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self._tabela.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        self._tabela.setAlternatingRowColors(True)
        self._tabela.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._tabela.horizontalHeader().setStretchLastSection(False)
        self._tabela.setColumnWidth(2, 158)
        self._tabela.setColumnWidth(5, 180)
        self._tabela.verticalHeader().setDefaultSectionSize(36)
        self._tabela.doubleClicked.connect(self._ao_duplo_clique)
        self._tabela.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._tabela.customContextMenuRequested.connect(self._ao_menu_contexto)
        splitter.addWidget(self._tabela)

        # Painel de detalhe — QTabWidget com abas Segmentos + Insights
        detail_tabs = QTabWidget()

        # ── Aba Segmentos ─────────────────────────────────────────────────
        seg_w = QWidget()
        lay_det = QVBoxLayout(seg_w)
        lay_det.setContentsMargins(4, 4, 4, 4)
        self._lbl_titulo = QLabel("Dê um duplo clique em uma sessão para ver os segmentos.")
        self._lbl_titulo.setWordWrap(True)
        self._txt_segmentos = QTextEdit()
        self._txt_segmentos.setReadOnly(True)
        self._txt_segmentos.setMaximumHeight(180)
        self._txt_segmentos.setPlaceholderText("Segmentos aparecerão aqui…")

        btns_det = QHBoxLayout()
        self._btn_reexportar = QPushButton("💾  Reexportar…")
        self._btn_reexportar.setEnabled(False)
        self._btn_reexportar.clicked.connect(self._ao_reexportar)
        self._btn_excluir = QPushButton("🗑  Excluir Sessão…")
        self._btn_excluir.setEnabled(False)
        self._btn_excluir.setToolTip(
            "Apaga permanentemente esta sessão e todos os seus segmentos do banco."
        )
        self._btn_excluir.clicked.connect(self._ao_excluir)
        self._review = QPushButton("Revisar e ouvir…")
        self._review.clicked.connect(self._open_review)
        self._protect = QPushButton("Proteger")
        self._protect.clicked.connect(lambda: self._change_audio(False))
        self._remove_audio = QPushButton("Excluir áudio…")
        self._remove_audio.clicked.connect(lambda: self._change_audio(True))
        self._clear_actions()
        btns_det.addWidget(self._review)
        btns_det.addWidget(self._btn_reexportar)
        btns_det.addWidget(self._protect)
        btns_det.addWidget(self._remove_audio)
        btns_det.addWidget(self._btn_excluir)
        btns_det.addStretch(1)

        lay_det.addWidget(self._lbl_titulo)
        lay_det.addWidget(self._txt_segmentos)
        lay_det.addLayout(btns_det)
        detail_tabs.addTab(seg_w, "📝  Segmentos")

        # ── Aba Insights ──────────────────────────────────────────────────
        self._insights_panel = InsightsPanel()
        self._insights_panel.generate_requested.connect(self._semantic_worker.generate_insights)
        self._insights_panel.cancel_requested.connect(self._semantic_worker.cancel_insights)
        self._insights_panel.check_db_requested.connect(self._semantic_worker.check_insights)
        self._semantic_worker.insight_progress.connect(self._insights_panel.apply_progress)
        self._semantic_worker.insights_ready.connect(self._insights_panel.apply_ready)
        self._semantic_worker.insights_error.connect(self._insights_panel.apply_error)
        self._semantic_worker.insights_check_result.connect(self._insights_panel.apply_check_result)
        detail_tabs.addTab(self._insights_panel, "✨  Insights")

        splitter.addWidget(detail_tabs)
        splitter.setSizes([220, 300])
        layout.addWidget(splitter, stretch=1)

        # Barra de status
        self._lbl_status = QLabel("Carregando sessões…")
        layout.addWidget(self._lbl_status)

    # ── Slots ─────────────────────────────────────────────────────────────

    @Slot()
    def _ao_buscar(self) -> None:
        self._trigger_load(self._busca.text())

    @Slot()
    def refresh(self) -> None:
        self._trigger_load(self._busca.text())

    def _trigger_load(self, search: str) -> None:
        self._lbl_status.setText("Buscando…")
        self._load_sessions_req.emit(search)

    @Slot(list)
    def _ao_sessions_carregadas(self, rows: list[SessionRow]) -> None:
        self._model.set_rows(rows)
        n = len(rows)
        self._lbl_status.setText(
            f"{n} sessão encontrada." if n == 1 else f"{n} sessões encontradas."
        )
        log.debug("session_history.sessions_loaded", count=n)

    @Slot(QModelIndex)
    def _ao_duplo_clique(self, index: QModelIndex) -> None:
        row = self._model.row_at(index.row())
        if row is None:
            return
        self._current_row = row
        self._clear_actions()
        self._lbl_titulo.setText("Carregando segmentos…")
        self._txt_segmentos.clear()
        self._btn_reexportar.setEnabled(False)
        self._btn_excluir.setEnabled(False)
        self._load_detail_req.emit(row.source_type, row.source_id)

    @Slot(object)
    def _ao_detalhe_carregado(self, detail: SessionDetail) -> None:
        r = detail.row
        if self._current_row is None or (r.source_type, r.source_id) != (
            self._current_row.source_type,
            self._current_row.source_id,
        ):
            return
        self._detail = detail
        ended = r.status in ("completed", "finished", "failed", "partial")
        self._review.setEnabled(ended and bool(detail.segments or detail.audio_count))
        for btn in (self._protect, self._remove_audio):
            btn.setVisible(ended and bool(detail.audio_count))
            btn.setEnabled(True)
        self._protect.setText("Retirar proteção" if detail.protected else "Proteger áudio")
        self._protect.setToolTip("A proteção impede a limpeza automática das faixas.")
        titulo = Path(r.title).name if r.source_type == "batch" else r.title
        duracao = ""
        if r.duration_sec:
            mins, secs = divmod(int(r.duration_sec), 60)
            duracao = f" | {mins}:{secs:02d}"
        tipo = "Arquivo" if r.source_type == "batch" else "Tempo real"
        estado = {
            "completed": "concluído",
            "finished": "finalizada",
            "cancelled": "cancelado",
            "failed": "falha",
            "running": "em andamento",
            "partial": "parcial",
        }.get(r.status, r.status)
        self._lbl_titulo.setText(
            f"<b>{escape(titulo)}</b>  •  {tipo}  •  "
            f"{escape(r.provider or '—')}  •  {escape(r.language or '—')}{duracao}  •  {escape(estado)}"
        )
        label = f" · v{detail.revision}"
        if detail.audio_count:
            prazo = (
                "protegido"
                if detail.protected
                else ("até " + detail.expires if detail.expires else "exclusão manual")
            )
            label += f" · {detail.audio_count} faixa(s) · {prazo}"
        self._lbl_titulo.setText(self._lbl_titulo.text() + label)
        linhas: list[str] = []
        for seg in detail.segments:
            ms, ss = divmod(int(seg.start_sec), 60)
            me, se = divmod(int(seg.end_sec), 60)
            spk = f" [{seg.speaker}]" if seg.speaker else ""
            linhas.append(f"[{ms}:{ss:02d} → {me}:{se:02d}]{spk}  {seg.text}")
        self._txt_segmentos.setPlainText(
            "\n".join(linhas) if linhas else "(sem segmentos finalizados)"
        )
        self._btn_reexportar.setEnabled(ended and bool(detail.segments))
        self._btn_excluir.setEnabled(ended or r.status == "cancelled")
        self._insights_panel.load_session(r.source_id, r.source_type)
        log.debug("session_history.detail_loaded", n_segs=len(detail.segments))

    def _clear_actions(self):
        self._detail = None
        self._review.setEnabled(False)
        self._protect.hide()
        self._remove_audio.hide()

    def _open_review(self):
        if not self._detail:
            return
        dialog = ReviewDialog(self._detail, self._busca.text(), self)
        dialog.exec()
        dialog.deleteLater()
        self._reload_detail()
        self.refresh()

    def _reload_detail(self):
        row = self._current_row
        if row:
            self._clear_actions()
            self._load_detail_req.emit(row.source_type, row.source_id)

    def _change_audio(self, remove):
        detail = self._detail
        if not detail or not detail.audio_count:
            return
        yes = QMessageBox.StandardButton.Yes
        cancel = QMessageBox.StandardButton.Cancel
        if (
            remove
            and QMessageBox.question(
                self,
                "Excluir áudio",
                f"Excluir as {detail.audio_count} faixa(s) desta sessão? O texto, o histórico e as análises serão mantidos.",
                yes | cancel,
                cancel,
            )
            != yes
        ):
            return
        sid = detail.row.source_id

        def change():
            with closing(get_connection()) as conn:
                if remove:
                    return remove_audio(conn, sid)
                conn.execute(
                    "UPDATE recording_tracks SET protected=? WHERE session_id=?",
                    (not detail.protected, sid),
                )
                return 0

        def done(pending):
            if pending:
                self._lbl_status.setText(
                    f"Biblioteca com {pending} exclusão(ões) pendente(s). Verifique a pasta em Configurações."
                )
            if self._detail is detail:
                self._reload_detail()

        def failed(exc):
            self._ao_erro(str(exc))
            self._reload_detail()

        self._protect.setEnabled(False)
        self._remove_audio.setEnabled(False)
        self._tasks.submit(change, done, failed)

    @Slot(int)
    def _show_pending(self, pending):
        QMessageBox.information(
            self,
            "Exclusão pendente",
            f"O histórico foi atualizado. A biblioteca ainda tem {pending} faixa(s) para excluir. Verifique a pasta e use Verificar pendências em Configurações.",
        )

    @Slot(str)
    def _ao_erro(self, msg: str) -> None:
        self._lbl_status.setText(f"⚠  Erro: {msg}")
        log.error("session_history.error", msg=msg)

    @Slot()
    def _ao_reexportar(self) -> None:
        if self._current_row is None:
            return
        row = self._current_row
        fmt, ok = _escolher_formato(self)
        if not ok or not fmt:
            return
        settings = get_settings()
        dest_dir = QFileDialog.getExistingDirectory(
            self,
            "Escolha a pasta de exportação",
            str(settings.exports_dir),
        )
        if not dest_dir:
            return
        stem = (
            Path(row.title).stem if row.source_type == "batch" else row.source_id.replace("-", "_")
        )
        dest = str(Path(dest_dir) / f"{Path(stem).name}.{fmt}")
        if (
            Path(dest).exists()
            and QMessageBox.question(
                self,
                "Substituir arquivo?",
                f"O arquivo {Path(dest).name} já existe. Substituir?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        self._lbl_status.setText("Exportando…")
        self._reexport_req.emit(row.source_type, row.source_id, fmt, dest)

    @Slot(str)
    def _ao_reexport_feito(self, dest: str) -> None:
        path = Path(dest)
        self._lbl_status.setText(f"✅  Exportado: {path.name}")
        QMessageBox.information(
            self,
            "Re-exportação Concluída ✅",
            f"Arquivo salvo em:\n{path}",
        )

    @Slot()
    def _ao_excluir(self) -> None:
        if self._current_row is None:
            return
        row = self._current_row
        titulo = Path(row.title).name if row.source_type == "batch" else row.title
        resp = QMessageBox.question(
            self,
            "Confirmar Exclusão",
            f"Apagar permanentemente a sessão\n\n<b>{escape(titulo)}</b>\n\n"
            "Serão excluídos a transcrição, as versões, as análises e as gravações da biblioteca, inclusive as protegidas. "
            "Arquivos importados e exportações serão mantidos. <b>Esta ação não pode ser desfeita.</b>",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if resp != QMessageBox.StandardButton.Yes:
            return
        self._btn_excluir.setEnabled(False)
        self._btn_reexportar.setEnabled(False)
        self._clear_actions()
        self._lbl_status.setText("Excluindo sessão…")
        self._semantic_worker.cancel_insights(row.source_id, row.source_type)
        self._delete_req.emit(row.source_type, row.source_id)

    @Slot(str, str)
    def _ao_exclusao_feita(self, source_type: str, source_id: str) -> None:
        self._clear_actions()
        self._current_row = None
        self._lbl_titulo.setText("Dê um duplo clique em uma sessão para ver os segmentos.")
        self._txt_segmentos.clear()
        self._btn_reexportar.setEnabled(False)
        self._btn_excluir.setEnabled(False)
        self._insights_panel.clear()
        log.info(
            "session_history.delete_done",
            source_type=source_type,
            source_id=source_id,
        )
        # Recarrega a lista para refletir a remoção
        self._trigger_load(self._busca.text())

    @Slot(object)
    def _ao_menu_contexto(self, pos) -> None:
        index = self._tabela.indexAt(pos)
        if not index.isValid():
            return
        row = self._model.row_at(index.row())
        if row is None:
            return
        menu = QMenu(self)
        act_detalhe = menu.addAction("🔍  Ver segmentos")
        act_export = menu.addAction("💾  Reexportar…")
        menu.addSeparator()
        act_excluir = menu.addAction("🗑  Excluir sessão…")
        chosen = menu.exec(self._tabela.viewport().mapToGlobal(pos))
        if chosen in (act_detalhe, act_export, act_excluir):
            self._ao_duplo_clique(index)
            if chosen == act_export and row.status != "running":
                self._ao_reexportar()
            elif chosen == act_excluir and row.status != "running":
                self._ao_excluir()

    # ── Ciclo de vida ─────────────────────────────────────────────────────

    @Slot(str, str)
    def request_auto_insights(self, session_id: str, source_type: str) -> None:
        """Dispara geração automática de insights ao concluir uma sessão.

        Chamado pela MainWindow quando ``settings.auto_insights = True``.
        Não toca em UI; o painel só reage se a sessão estiver selecionada.
        """
        log.info(
            "session_history.auto_insights",
            session_id=session_id,
            source_type=source_type,
        )
        self._semantic_worker.generate_insights(session_id, source_type)

    @Slot()
    def _cleanup_thread(self) -> None:
        if self._thread.isRunning():
            self._thread.quit()
            self._thread.wait(2000)
        self._semantic_worker.stop()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._cleanup_thread()
        super().closeEvent(event)
