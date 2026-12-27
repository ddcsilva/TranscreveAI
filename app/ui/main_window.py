"""Janela principal do TranscreveAI — interface totalmente em Português (Brasil)."""

from __future__ import annotations

import datetime
import sqlite3
from html import escape
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QAction, QColor, QDesktopServices, QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStatusBar,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app import __version__
from app.core.config import get_settings
from app.core.events import JobStatus, JobStatusEvent, ProgressEvent, SegmentEvent
from app.core.logging import get_logger
from app.core.runtime import RuntimeInfo, probe_runtime, resolve_compute_type, resolve_device
from app.transcription.schemas import TranscriptionParams
from app.ui.tasks import Tasks
from app.workers.job_queue import JobQueue
from app.workers.qt_worker import start_worker_thread

log = get_logger(__name__)

# ─── Catálogos ───────────────────────────────────────────────────────────────

_MODELOS: list[tuple[str, str]] = [
    ("turbo — multilíngue, padrão", "turbo"),
    ("tiny  — CPU, ultra-rápido, qualidade menor", "tiny"),
    ("base  — CPU, rápido, qualidade razoável", "base"),
    ("small — CPU, bom equilíbrio velocidade/qualidade", "small"),
    ("medium — GPU recomendada, boa qualidade", "medium"),
    ("large-v2 — GPU recomendada, excelente qualidade", "large-v2"),
    ("large-v3 — GPU recomendada, melhor qualidade geral ★", "large-v3"),
    ("distil-large-v3 — GPU, somente inglês", "distil-large-v3"),
    ("distil-medium.en — GPU, inglês apenas, muito rápido", "distil-medium.en"),
]

_IDIOMAS: list[tuple[str, str]] = [
    ("Detectar automaticamente", ""),
    ("Português (Brasil)", "pt"),
    ("Inglês", "en"),
    ("Espanhol", "es"),
    ("Francês", "fr"),
    ("Alemão", "de"),
    ("Italiano", "it"),
    ("Japonês", "ja"),
    ("Chinês (Mandarim)", "zh"),
    ("Árabe", "ar"),
    ("Russo", "ru"),
    ("Coreano", "ko"),
    ("Hindi", "hi"),
]

# Índices das colunas da tabela de jobs
_COL_ARQUIVO = 0
_COL_IDIOMA = 1
_COL_DURACAO = 2
_COL_STATUS = 3
_COL_PROGRESSO = 4
_COL_ETAPA = 5
_COL_JOBID = 6  # oculta

# Traduções pt-BR para status e etapas
_STATUS_PT: dict[str, str] = {
    "pending": "aguardando",
    "running": "processando",
    "completed": "concluído",
    "failed": "falha",
    "cancelled": "cancelado",
}

_ETAPA_PT: dict[str, str] = {
    "queued": "na fila",
    "probing": "analisando mídia",
    "extracting_audio": "extraindo áudio",
    "vad": "detectando voz",
    "transcribing": "transcrevendo",
    "aligning": "alinhando palavras",
    "diarizing": "identificando falantes",
    "exporting": "exportando",
    "persisting": "salvando",
    "done": "concluído",
}


class _TabelaComArrastar(QTableWidget):
    """QTableWidget com suporte a arrastar e soltar arquivos do Explorer."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self._cb_drop = None

    def set_callback_drop(self, cb) -> None:
        self._cb_drop = cb

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths and self._cb_drop is not None:
            self._cb_drop(paths)
        event.acceptProposedAction()


# ─── Worker de detecção de runtime (roda em QThread) ─────────────────────────


class _RuntimeProbeWorker(QObject):
    done = Signal(object)  # RuntimeInfo

    @Slot()
    def run(self) -> None:
        self.done.emit(probe_runtime())


# ─── Janela Principal ─────────────────────────────────────────────────────────


class MainWindow(QMainWindow):
    # Signal emitido pela pipeline RT (de outra thread) e entregue na main thread pelo Qt
    _rt_segment = Signal(SegmentEvent)

    def __init__(self) -> None:
        super().__init__()
        theme = Path(__file__).parent / "styles" / "dark.qss"
        self.setStyleSheet(theme.read_text(encoding="utf-8"))
        self.setWindowTitle("TranscreveAI — Transcrição Local com Whisper")
        self.resize(1200, 800)
        self.setMinimumSize(900, 600)

        self.settings = get_settings()
        # Placeholder até probe assíncrono completar (não bloqueia abertura da janela)
        self.runtime = RuntimeInfo(
            cuda_available=False,
            cuda_device_count=0,
            cuda_device_name=None,
            ffmpeg_path=None,
            ffprobe_path=None,
        )

        self.queue = JobQueue()
        self.thread, self.worker = start_worker_thread(self.queue)
        self.worker.progress.connect(self._ao_progresso)
        self.worker.status_changed.connect(self._ao_status)
        self.worker.segment.connect(self._ao_segmento)
        self._rt_segment.connect(self._ao_segmento)

        self._linha_por_job: dict[str, int] = {}
        self._pipeline_rt = None
        self._rt_tasks = Tasks(self)
        self._close_after_rt = False
        self._rt_timer = QTimer(self)
        self._rt_timer.timeout.connect(self._rt_levels)
        self._rt_state = "idle"
        self._rt_conn = None
        self._last_rt_session_id: str | None = None

        self._construir_ui()
        self._construir_menu()
        self._iniciar_probe_runtime()

    # ════════════════════════════════════════════════════════════════════════
    # Detecção de Runtime (assíncrona)
    # ════════════════════════════════════════════════════════════════════════

    def _iniciar_probe_runtime(self) -> None:
        """Dispara probe_runtime() em thread separada — janela abre imediatamente."""
        self._probe_thread = QThread(self)
        self._probe_worker = _RuntimeProbeWorker()
        self._probe_worker.moveToThread(self._probe_thread)
        self._probe_worker.done.connect(self._ao_runtime_detectado)
        self._probe_worker.done.connect(self._probe_thread.quit)
        self._probe_thread.started.connect(self._probe_worker.run)
        self._probe_thread.finished.connect(self._probe_worker.deleteLater)
        self._probe_thread.start()

    @Slot(object)
    def _ao_runtime_detectado(self, rt: RuntimeInfo) -> None:
        self.runtime = rt
        gpu_d = f"✅ {rt.cuda_device_name}" if rt.cuda_available else "❌ não detectada"
        self.cfg_dispositivo.setToolTip(
            f"GPU detectada: {gpu_d}\n\n"
            "Automático → usa GPU NVIDIA se houver, senão CPU\n"
            "GPU CUDA   → usa CPU se a GPU não estiver disponível\n"
            "CPU        → sempre funciona, lento para modelos grandes"
        )
        self._atualizar_status_runtime()
        self._log_boas_vindas()

    # ════════════════════════════════════════════════════════════════════════
    # Construção da Interface
    # ════════════════════════════════════════════════════════════════════════

    def _construir_ui(self) -> None:
        raiz = QWidget()
        self.setCentralWidget(raiz)
        layout = QVBoxLayout(raiz)
        layout.setSpacing(6)
        layout.setContentsMargins(8, 8, 8, 8)

        self.abas = QTabWidget()
        self.abas.addTab(self._aba_transcricao(), "🎙  Transcrição")
        self.abas.addTab(self._aba_tempo_real(), "🔴  Tempo Real")
        self.abas.addTab(self._aba_configuracoes(), "⚙  Configurações")
        # Aba de histórico — inserida no final para não alterar índices existentes
        from app.ui.widgets.session_history import SessionHistoryWidget

        self._session_history = SessionHistoryWidget()
        self.abas.addTab(self._session_history, "📋  Sessões")
        self.abas.currentChanged.connect(self._ao_mudar_aba)
        layout.addWidget(self.abas, stretch=3)

        caixa_log = QGroupBox("Atividade")
        lay_log = QVBoxLayout(caixa_log)
        lay_log.setContentsMargins(4, 4, 4, 4)
        self.painel_log = QPlainTextEdit()
        self.painel_log.setReadOnly(True)
        self.painel_log.setMaximumBlockCount(3000)
        self.painel_log.setMaximumHeight(120)
        self.painel_log.setPlaceholderText("Eventos do sistema aparecerão aqui…")
        lay_log.addWidget(self.painel_log)
        layout.addWidget(caixa_log, stretch=1)

        self.setStatusBar(QStatusBar())

    # ── Aba Transcrição ──────────────────────────────────────────────────

    @Slot(int)
    def _ao_mudar_aba(self, index: int) -> None:
        if self.abas.widget(index) is self._session_history:
            self._session_history.refresh()

    def _aba_transcricao(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(6)

        barra = QHBoxLayout()
        self.btn_adicionar = QPushButton("➕  Adicionar Arquivos…")
        self.btn_adicionar.setObjectName("primary")
        self.btn_adicionar.setMinimumHeight(36)
        self.btn_adicionar.setToolTip(
            "Abre um seletor para escolher arquivos de áudio ou vídeo.\n"
            "Formatos: MP3, WAV, M4A, FLAC, OGG, MP4, MKV, MOV, AVI, WEBM…\n\n"
            "Atalho: Ctrl+O"
        )
        self.btn_adicionar.clicked.connect(self._ao_adicionar_arquivos)

        self.btn_cancelar = QPushButton("⏹  Cancelar")
        self.btn_cancelar.setEnabled(False)
        self.btn_cancelar.setToolTip("Cancela o processamento do job selecionado.")
        self.btn_cancelar.clicked.connect(self._ao_cancelar_selecionado)

        self.btn_exportar = QPushButton("💾  Exportar…")
        self.btn_exportar.setEnabled(False)
        self.btn_exportar.setToolTip(
            "Exporta a transcrição concluída nos formatos:\n"
            "  • TXT  — texto simples\n"
            "  • MD   — Markdown com timestamps\n"
            "  • JSON — estrutura completa\n"
            "  • SRT  — legendas para players de vídeo\n"
            "  • VTT  — legendas para web\n\nAtalho: Ctrl+E"
        )
        self.btn_exportar.clicked.connect(self._ao_exportar_selecionado)

        self.btn_abrir_pasta = QPushButton("📁  Exportações")
        self.btn_abrir_pasta.setToolTip(
            f"Abre no Explorer a pasta de exportações:\n{self.settings.exports_dir}"
        )
        self.btn_abrir_pasta.clicked.connect(self._ao_abrir_pasta_exportacoes)

        barra.addWidget(self.btn_adicionar)
        barra.addWidget(self.btn_cancelar)
        barra.addWidget(self.btn_exportar)
        barra.addStretch(1)
        barra.addWidget(self.btn_abrir_pasta)
        layout.addLayout(barra)

        dica = QLabel("💡  Arraste e solte arquivos de áudio ou vídeo diretamente nesta área")
        dica.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dica.setObjectName("dragHint")
        layout.addWidget(dica)

        self.tabela = _TabelaComArrastar()
        self.tabela.setColumnCount(7)
        self.tabela.verticalHeader().setDefaultSectionSize(36)
        self.tabela.setHorizontalHeaderLabels(
            ["Arquivo", "Idioma", "Duração", "Status", "Progresso", "Etapa", "ID"]
        )
        self.tabela.horizontalHeader().setSectionResizeMode(
            _COL_ARQUIVO, QHeaderView.ResizeMode.Stretch
        )
        self.tabela.horizontalHeader().setSectionResizeMode(
            _COL_PROGRESSO, QHeaderView.ResizeMode.Fixed
        )
        self.tabela.setColumnWidth(_COL_IDIOMA, 96)
        self.tabela.setColumnWidth(_COL_ETAPA, 205)
        self.tabela.setColumnWidth(_COL_DURACAO, 80)
        self.tabela.setColumnWidth(_COL_STATUS, 110)
        self.tabela.setColumnWidth(_COL_PROGRESSO, 130)
        self.tabela.setColumnHidden(_COL_JOBID, True)
        self.tabela.setSelectionBehavior(self.tabela.SelectionBehavior.SelectRows)
        self.tabela.setEditTriggers(self.tabela.EditTrigger.NoEditTriggers)
        self.tabela.setAlternatingRowColors(True)
        self.tabela.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tabela.customContextMenuRequested.connect(self._menu_contexto_tabela)
        self.tabela.selectionModel().selectionChanged.connect(self._ao_selecao_mudou)
        self.tabela.set_callback_drop(self._adicionar_por_caminhos)
        layout.addWidget(self.tabela, stretch=2)

        caixa_seg = QGroupBox("Texto da transcrição")
        lay_seg = QVBoxLayout(caixa_seg)
        self.painel_transcricao = QPlainTextEdit()
        self.painel_transcricao.setReadOnly(True)
        self.painel_transcricao.setMinimumHeight(135)
        self.painel_transcricao.setPlaceholderText(
            "Os segmentos transcritos aparecerão aqui em tempo real enquanto o modelo processa o áudio…"
        )
        lay_seg.addWidget(self.painel_transcricao)
        layout.addWidget(caixa_seg, stretch=1)
        return w

    # ── Aba Tempo Real ───────────────────────────────────────────────────

    def _aba_tempo_real(self) -> QWidget:
        from app.realtime.capture import list_loopback_devices, list_microphones
        from app.settings.profiles import all_profiles, get_profile

        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(8)

        aviso = QLabel(
            "O áudio do sistema inclui outros aplicativos e notificações. "
            "Use fones e obtenha a autorização dos participantes antes de capturar."
        )
        aviso.setWordWrap(True)
        aviso.setObjectName("warningLabel")
        layout.addWidget(aviso)

        caixa_cfg = QGroupBox("Perfil e Captura")
        form = QFormLayout(caixa_cfg)
        form.setVerticalSpacing(8)

        # Perfil operacional
        self.rt_perfil = QComboBox()
        for cfg in all_profiles():
            self.rt_perfil.addItem(cfg.label, cfg.profile.value)
        _sel_combo(self.rt_perfil, self.settings.default_profile)
        self.rt_perfil.setToolTip(
            "Economy        -> modelo pequeno, baixo consumo\n"
            "Balanced       -> turbo multilíngue (recomendado)\n"
            "Ultra Realtime -> Deepgram cloud, baixissima latencia (requer chave)\n"
            "Premium        -> large-v3 local, maxima qualidade (latencia maior)\n"
            "Offline Safe   -> cloud bloqueado mesmo com chave"
        )
        self.rt_perfil.currentIndexChanged.connect(self._ao_perfil_mudou)
        form.addRow("Perfil:", self.rt_perfil)

        self.rt_descricao_perfil = QLabel(get_profile(self.settings.default_profile).description)
        self.rt_descricao_perfil.setWordWrap(True)
        self.rt_descricao_perfil.setObjectName("noteLabel")
        form.addRow(self.rt_descricao_perfil)

        # Status credenciais cloud (sem expor a chave)
        dg_status = (
            "✅ chave configurada" if self.settings.deepgram_api_key else "⚪ chave não configurada"
        )
        gq_status = (
            "✅ chave configurada" if self.settings.groq_api_key else "⚪ chave não configurada"
        )
        self.rt_cloud_status = QLabel(
            f"Nuvem · Deepgram {dg_status}  •  Groq {gq_status}  •  "
            f"Envio autorizado · {'sim' if self.settings.allow_cloud else 'não'}"
        )
        self.rt_cloud_status.setWordWrap(True)
        self.rt_cloud_status.setObjectName("noteLabel")
        form.addRow(self.rt_cloud_status)

        self.rt_fonte = QComboBox()
        self.rt_fonte.addItem("🎤  Microfone", "mic")
        self.rt_fonte.addItem("🔊  Áudio do Sistema (loopback)", "loopback")
        self.rt_fonte.addItem("Microfone + sistema · duas faixas locais", "mix")
        self.rt_fonte.setToolTip(
            "Microfone  → captura sua voz.\n"
            "Loopback   → captura o áudio que toca no PC (requer pacote soundcard)."
        )
        form.addRow("Fonte de áudio:", self.rt_fonte)

        self.rt_dispositivo = QComboBox()
        self.rt_dispositivo.addItem("(dispositivo padrão do sistema)", None)
        for d in list_microphones():
            self.rt_dispositivo.addItem(f"{d.index}: {d.name}", d.index)
        self.rt_dispositivo.setToolTip(
            "Microfone específico. Mantenha padrão se não tiver certeza."
        )
        form.addRow("Dispositivo:", self.rt_dispositivo)

        n_lb = len(list_loopback_devices())
        lbl_lb = QLabel(
            f"✅  {n_lb} dispositivo(s) loopback detectado(s)."
            if n_lb > 0
            else "❌  Loopback indisponível. Verifique o complemento e o dispositivo de saída."
        )
        lbl_lb.setWordWrap(True)
        form.addRow(lbl_lb)
        self.rt_record = QCheckBox("Salvar áudio desta sessão na biblioteca local")
        self.rt_record.setToolTip("Sem esta opção, apenas o texto fica no histórico.")
        form.addRow(self.rt_record)
        row = QHBoxLayout()
        self.rt_probe = QPushButton("Testar níveis por 3 s")
        self.rt_probe.clicked.connect(self._rt_probe)
        self.rt_feedback = QLabel("Teste local sem salvar ou transmitir áudio.")
        self.rt_feedback.setTextFormat(Qt.TextFormat.PlainText)
        self.rt_feedback.setWordWrap(True)
        row.addWidget(self.rt_probe)
        row.addSpacing(10)
        row.addWidget(self.rt_feedback, 1)
        form.addRow(row)
        self._ao_perfil_mudou()
        self.rt_fonte.currentIndexChanged.connect(self._rt_source)
        self._rt_source()
        layout.addWidget(caixa_cfg)

        btns = QHBoxLayout()
        self.rt_btn_iniciar = QPushButton("▶  Iniciar Captura")
        self.rt_btn_iniciar.setObjectName("primary")
        self.rt_btn_iniciar.setMinimumHeight(36)
        self.rt_btn_parar = QPushButton("⏹  Parar Captura")
        self.rt_btn_parar.setMinimumHeight(36)
        self.rt_btn_parar.setEnabled(False)
        self.rt_btn_exportar = QPushButton("💾  Exportar Sessão…")
        self.rt_btn_exportar.setMinimumHeight(36)
        self.rt_btn_exportar.setEnabled(False)
        self.rt_btn_exportar.setToolTip(
            "Exporta os segmentos da última sessão (TXT, MD, JSON, SRT, VTT)"
        )
        self.rt_btn_iniciar.clicked.connect(self._ao_rt_iniciar)
        self.rt_btn_parar.clicked.connect(self._ao_rt_parar)
        self.rt_btn_exportar.clicked.connect(self._ao_rt_exportar)
        btns.addWidget(self.rt_btn_iniciar)
        btns.addWidget(self.rt_btn_parar)
        btns.addWidget(self.rt_btn_exportar)
        btns.addStretch(1)
        layout.addLayout(btns)

        caixa_rt = QGroupBox("Transcrição em Tempo Real")
        lay_rt = QVBoxLayout(caixa_rt)
        self.painel_rt = QPlainTextEdit()
        self.painel_rt.setReadOnly(True)
        self.painel_rt.setPlaceholderText("A transcrição em tempo real aparecerá aqui…")
        lay_rt.addWidget(self.painel_rt)
        layout.addWidget(caixa_rt, stretch=1)
        # Estado para atualizar in-place segmentos parciais por (job_id, index)
        self._rt_blocos: dict[tuple[str, int], int] = {}
        return w

    @Slot(int)
    def _ao_llm_modelo_mudou(self, index: int) -> None:
        """Atualiza settings quando o usuário troca o modelo de IA de insights."""
        data = self.cfg_llm_modelo.itemData(index)
        if data is None:
            return
        provider, model_id = data
        self.settings.llm_provider = provider  # type: ignore[assignment]
        if provider == "ollama":
            self.settings.ollama_model = model_id
        else:
            self.settings.gemini_model = model_id
        self._session_history._insights_panel.update_destination()
        # Persiste para o próximo início da aplicação
        try:
            from dotenv import set_key

            env_file = str(Path.cwd() / ".env")
            set_key(env_file, "TRANSCREVEAI_LLM_PROVIDER", provider)
            if provider == "ollama":
                set_key(env_file, "TRANSCREVEAI_OLLAMA_MODEL", model_id)
            else:
                set_key(env_file, "TRANSCREVEAI_GEMINI_MODEL", model_id)
        except Exception as exc:  # noqa: BLE001
            log.warning("main_window.llm_persist_failed", error=str(exc))

    @Slot()
    def _ao_perfil_mudou(self) -> None:
        from app.settings.profiles import get_profile

        codigo = self.rt_perfil.currentData() or "balanced"
        try:
            cfg = get_profile(codigo)
            self.rt_descricao_perfil.setText(cfg.description)
            if cfg.allow_cloud:
                self.rt_record.setChecked(False)
                if self.rt_fonte.currentData() == "mix":
                    self.rt_fonte.setCurrentIndex(0)
            self.rt_fonte.model().item(2).setEnabled(not cfg.allow_cloud)
            self.rt_record.setEnabled(not cfg.allow_cloud and self._rt_state == "idle")
        except Exception:  # noqa: BLE001
            log.warning("profile_update_failed")

    # ── Aba Configurações ────────────────────────────────────────────────

    def _aba_configuracoes(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        layout = QVBoxLayout(inner)
        layout.setSpacing(14)
        layout.setContentsMargins(12, 12, 12, 12)

        # Modelo
        caixa_m = QGroupBox("Modelo de Reconhecimento de Fala (Whisper)")
        form_m = QFormLayout(caixa_m)
        form_m.setVerticalSpacing(10)
        self.cfg_modelo = QComboBox()
        for rotulo, valor in _MODELOS:
            self.cfg_modelo.addItem(rotulo, valor)
        if self.cfg_modelo.findData(self.settings.model) < 0:
            self.cfg_modelo.addItem(self.settings.model, self.settings.model)
        _sel_combo(self.cfg_modelo, self.settings.model)
        self.cfg_modelo.setToolTip(
            "tiny / base / small  → CPU (sem GPU), rápidos, qualidade menor\n"
            "medium               → GPU recomendada\n"
            "large-v2 / large-v3  → GPU ≥ 4 GB VRAM, melhor qualidade\n"
            "distil-large-v3      → GPU, somente inglês\n\n"
            "Primeiro uso: baixa ~1–3 GB do Hugging Face automaticamente."
        )
        form_m.addRow("Modelo:", self.cfg_modelo)
        nota_m = QLabel("ℹ️  Na primeira execução o modelo é baixado e armazenado em cache local.")
        nota_m.setWordWrap(True)
        nota_m.setObjectName("noteLabel")
        form_m.addRow(nota_m)
        layout.addWidget(caixa_m)

        # Hardware
        caixa_hw = QGroupBox("Hardware e Desempenho")
        form_hw = QFormLayout(caixa_hw)
        form_hw.setVerticalSpacing(10)

        self.cfg_dispositivo = QComboBox()
        self.cfg_dispositivo.addItem("Automático (GPU se disponível, senão CPU)", "auto")
        self.cfg_dispositivo.addItem("GPU — CUDA (placa NVIDIA)", "cuda")
        self.cfg_dispositivo.addItem("CPU (funciona sempre, mais lento)", "cpu")
        _sel_combo(self.cfg_dispositivo, self.settings.device)
        self.cfg_dispositivo.setToolTip(
            "GPU detectada: detectando…\n\n"
            "Automático → usa GPU NVIDIA se houver, senão CPU\n"
            "GPU CUDA   → usa CPU se a GPU não estiver disponível\n"
            "CPU        → sempre funciona, lento para modelos grandes"
        )
        form_hw.addRow("Processador:", self.cfg_dispositivo)

        self.cfg_precisao = QComboBox()
        self.cfg_precisao.addItem("Automático (float16 GPU / int8 CPU)", "auto")
        self.cfg_precisao.addItem("float16  — melhor qualidade GPU", "float16")
        self.cfg_precisao.addItem("int8_float16  — equilíbrio GPU (menos VRAM)", "int8_float16")
        self.cfg_precisao.addItem("int8  — mais econômico (CPU ou GPU)", "int8")
        self.cfg_precisao.addItem("float32  — máxima precisão (muito lento)", "float32")
        _sel_combo(self.cfg_precisao, self.settings.compute_type)
        self.cfg_precisao.setToolTip(
            "float16       → padrão GPU, equilíbrio perfeito\n"
            "int8_float16  → reduz VRAM ~30%, qualidade quase igual\n"
            "int8          → mínimo de memória, bom para CPU\n"
            "Se aparecer 'out of memory', use int8_float16."
        )
        form_hw.addRow("Tipo de cálculo:", self.cfg_precisao)

        self.cfg_lote = QSpinBox()
        self.cfg_lote.setRange(1, 64)
        self.cfg_lote.setValue(self.settings.batch_size)
        self.cfg_lote.setToolTip(
            "Segmentos processados simultaneamente.\n"
            "Maior = mais rápido, porém mais VRAM.\n"
            "Reduza para 4 ou 2 se ocorrer erro de VRAM."
        )
        form_hw.addRow("Tamanho do lote (batch):", self.cfg_lote)

        self.label_runtime = QLabel()
        self.label_runtime.setWordWrap(True)
        self.label_runtime.setObjectName("runtimeInfo")
        form_hw.addRow("Ambiente detectado:", self.label_runtime)
        layout.addWidget(caixa_hw)

        # Idioma e Tarefa
        caixa_i = QGroupBox("Idioma e Tarefa")
        form_i = QFormLayout(caixa_i)
        form_i.setVerticalSpacing(10)
        self.cfg_idioma = QComboBox()
        for rotulo, codigo in _IDIOMAS:
            self.cfg_idioma.addItem(rotulo, codigo)
        _sel_combo(self.cfg_idioma, self.settings.language or "")
        self.cfg_idioma.setToolTip(
            "Detectar automaticamente → mais flexível, um pouco mais lento\n"
            "Idioma específico → mais rápido e preciso quando o idioma é conhecido\n\n"
            "Para vídeos em Português, selecione 'Português (Brasil)'."
        )
        form_i.addRow("Idioma do áudio:", self.cfg_idioma)

        self.cfg_tarefa = QComboBox()
        self.cfg_tarefa.addItem("Transcrever — manter o idioma original", "transcribe")
        self.cfg_tarefa.addItem("Traduzir para Inglês", "translate")
        self.cfg_tarefa.setToolTip(
            "Transcrever → produz texto no idioma do áudio\n"
            "Traduzir    → converte diretamente para inglês"
        )
        form_i.addRow("Tarefa:", self.cfg_tarefa)
        layout.addWidget(caixa_i)

        # Qualidade
        caixa_q = QGroupBox("Qualidade e Filtros")
        form_q = QFormLayout(caixa_q)
        form_q.setVerticalSpacing(10)

        self.cfg_vad = QCheckBox("Ativar detecção de voz — VAD (Silero)")
        self.cfg_vad.setChecked(self.settings.vad_enabled)
        self.cfg_vad.setToolTip(
            "Remove silêncios antes de enviar ao modelo → mais rápido e preciso.\n"
            "✅ Recomendado manter ativado."
        )
        form_q.addRow(self.cfg_vad)
        self.cfg_normalizar = QCheckBox("Normalizar volume antes da transcrição (FFmpeg)")
        form_q.addRow(self.cfg_normalizar)

        self.cfg_timestamps_palavra = QCheckBox("Gerar timestamps por palavra")
        self.cfg_timestamps_palavra.setToolTip(
            "Marcações de tempo para cada palavra individual.\n"
            "Útil para karaokê e análise detalhada.\n"
            "⚠️ Aumenta o tempo de processamento."
        )
        form_q.addRow(self.cfg_timestamps_palavra)

        self.cfg_feixe = QSpinBox()
        self.cfg_feixe.setRange(1, 10)
        self.cfg_feixe.setValue(5)
        self.cfg_feixe.setToolTip("Beam search: 1 = mais rápido, 5 = padrão ★, 10 = mais preciso.")
        form_q.addRow("Tamanho do feixe:", self.cfg_feixe)
        layout.addWidget(caixa_q)

        # Diarização
        caixa_dia = QGroupBox("Diarização de Falantes — Quem Falou o Quê")
        form_dia = QFormLayout(caixa_dia)
        form_dia.setVerticalSpacing(10)
        self.cfg_diarizacao = QCheckBox("Identificar falantes localmente (sherpa-onnx)")
        self.cfg_diarizacao.setToolTip("Atribui um rótulo anônimo a cada falante detectado.")
        form_dia.addRow(self.cfg_diarizacao)
        nota = QLabel(
            "Requer o complemento diarization. No primeiro uso, o aplicativo baixa "
            "cerca de 47 MB de modelos públicos. O áudio permanece no computador."
        )
        nota.setWordWrap(True)
        nota.setObjectName("noteLabel")
        form_dia.addRow(nota)
        layout.addWidget(caixa_dia)

        # IA — Modelo de Insights
        _LLM_MODELOS = [
            # ── Ollama (local) ────────────────────────────────────────────
            ("Qwen3 1.7B — Ollama", "ollama", "qwen3:1.7b"),
            ("Qwen3 8B — Ollama", "ollama", "qwen3:8b"),
            ("Qwen3 14B — Ollama ★", "ollama", "qwen3:14b"),
            # ── Google Gemini (cloud) ─────────────────────────────────────
            ("Gemini 3 Flash Preview ★ — cloud (Google)", "gemini", "gemini-3-flash-preview"),
            ("Gemini 3.1 Flash Lite — cloud (Google)", "gemini", "gemini-3.1-flash-lite"),
            ("Gemini 2.5 Flash — cloud (Google)", "gemini", "gemini-2.5-flash"),
            ("Gemini 2.5 Flash Lite — cloud (Google)", "gemini", "gemini-2.5-flash-lite"),
            ("Gemini 3.1 Pro Preview — cloud (Google)", "gemini", "gemini-3.1-pro-preview"),
            ("Gemini 2.5 Pro — cloud (Google)", "gemini", "gemini-2.5-pro"),
        ]
        caixa_llm = QGroupBox("IA — Modelo de Insights")
        form_llm = QFormLayout(caixa_llm)
        form_llm.setVerticalSpacing(10)

        self.cfg_llm_modelo = QComboBox()
        for rotulo, provider, model_id in _LLM_MODELOS:
            self.cfg_llm_modelo.addItem(rotulo, (provider, model_id))
        self.cfg_llm_modelo.setToolTip(
            "Modelo usado para gerar Resumo, Tópicos e Destaques.\n\n"
            "Qwen3 1.7B / 8B / 14B → Ollama no servidor configurado\n"
            "Gemini envia texto ao Google (requer TRANSCREVEAI_ALLOW_CLOUD=true e GEMINI_API_KEY)"
        )
        # Selecionar o modelo atualmente configurado
        _cur_provider = getattr(self.settings, "llm_provider", "ollama")
        _cur_model = (
            getattr(self.settings, "gemini_model", "")
            if _cur_provider == "gemini"
            else getattr(self.settings, "ollama_model", "qwen3:14b")
        )
        for _i in range(self.cfg_llm_modelo.count()):
            _p, _m = self.cfg_llm_modelo.itemData(_i)
            if _p == _cur_provider and _m == _cur_model:
                self.cfg_llm_modelo.setCurrentIndex(_i)
                break
        else:
            self.cfg_llm_modelo.addItem(
                f"{_cur_model} ({_cur_provider})", (_cur_provider, _cur_model)
            )
            self.cfg_llm_modelo.setCurrentIndex(self.cfg_llm_modelo.count() - 1)
        self.cfg_llm_modelo.currentIndexChanged.connect(self._ao_llm_modelo_mudou)
        form_llm.addRow("Modelo:", self.cfg_llm_modelo)

        _gemini_status = (
            "✅ chave configurada"
            if getattr(self.settings, "gemini_api_key", None)
            else "⚪ sem chave — adicione GEMINI_API_KEY no .env para usar Gemini"
        )
        if not self.settings.allow_cloud:
            _gemini_status = "Nuvem bloqueada. Gemini requer TRANSCREVEAI_ALLOW_CLOUD=true no .env."
        self._lbl_gemini_status = QLabel(_gemini_status)
        self._lbl_gemini_status.setWordWrap(True)
        self._lbl_gemini_status.setObjectName("noteLabel")
        form_llm.addRow("Gemini API Key:", self._lbl_gemini_status)

        self.cfg_auto_insights = QCheckBox("Gerar insights automaticamente ao concluir transcrição")
        self.cfg_auto_insights.setChecked(getattr(self.settings, "auto_insights", False))
        self.cfg_auto_insights.setToolTip(
            "Quando ativo, o pipeline de resumo/tópicos/destaques é iniciado\n"
            "automaticamente assim que uma transcrição batch é concluída."
        )
        self.cfg_auto_insights.toggled.connect(
            lambda checked: setattr(self.settings, "auto_insights", checked)
        )
        form_llm.addRow(self.cfg_auto_insights)
        layout.addWidget(caixa_llm)
        from app.ui.widgets.library_settings import LibrarySettings

        self.library_settings = LibrarySettings()
        layout.addWidget(self.library_settings)

        layout.addStretch(1)
        scroll.setWidget(inner)
        return scroll

    # ════════════════════════════════════════════════════════════════════════
    # Menu
    # ════════════════════════════════════════════════════════════════════════

    def _construir_menu(self) -> None:
        menu_arq = self.menuBar().addMenu("&Arquivo")

        a = QAction("➕  &Adicionar arquivos…", self)
        a.setShortcut("Ctrl+O")
        a.triggered.connect(self._ao_adicionar_arquivos)
        menu_arq.addAction(a)

        a = QAction("💾  &Exportar selecionado…", self)
        a.setShortcut("Ctrl+E")
        a.triggered.connect(self._ao_exportar_selecionado)
        menu_arq.addAction(a)

        menu_arq.addSeparator()

        a = QAction("📁  Abrir pasta de exportações", self)
        a.triggered.connect(self._ao_abrir_pasta_exportacoes)
        menu_arq.addAction(a)

        menu_arq.addSeparator()

        a = QAction("&Sair", self)
        a.setShortcut("Ctrl+Q")
        a.triggered.connect(self.close)
        menu_arq.addAction(a)

        menu_ajuda = self.menuBar().addMenu("A&juda")

        a = QAction("📖  Abrir Manual…", self)
        a.triggered.connect(self._ao_abrir_manual)
        menu_ajuda.addAction(a)

        menu_ajuda.addSeparator()

        a = QAction("Sobre o TranscreveAI", self)
        a.triggered.connect(self._ao_sobre)
        menu_ajuda.addAction(a)

    # ════════════════════════════════════════════════════════════════════════
    # Status Runtime
    # ════════════════════════════════════════════════════════════════════════

    def _atualizar_status_runtime(self) -> None:
        rt = self.runtime
        dev = resolve_device(self.settings.device, rt)
        gpu_txt = (
            f"✅  GPU: {rt.cuda_device_name}" if rt.cuda_available else "❌  GPU: não detectada"
        )
        ff_txt = "✅  FFmpeg: disponível" if rt.ffmpeg_available else "❌  FFmpeg: NÃO ENCONTRADO"
        self.label_runtime.setText(f"{gpu_txt}\n{ff_txt}\nDispositivo efetivo: {dev.upper()}")
        self.statusBar().showMessage(
            f"  {'GPU: ' + rt.cuda_device_name if rt.cuda_available else 'CPU'}  │  "
            f"Dispositivo: {dev.upper()}  │  "
            f"{'✅ FFmpeg' if rt.ffmpeg_available else '❌ FFmpeg AUSENTE'}"
        )
        if not rt.ffmpeg_available:
            QMessageBox.critical(
                self,
                "FFmpeg não encontrado",
                "O FFmpeg não foi encontrado no PATH.\n\n"
                "Instale com:\n    winget install yt-dlp.FFmpeg\n\n"
                "Após instalar, reinicie o TranscreveAI.",
            )

    # ════════════════════════════════════════════════════════════════════════
    # Parâmetros de Transcrição
    # ════════════════════════════════════════════════════════════════════════

    def _construir_params(self) -> TranscriptionParams:
        dev_pref = self.cfg_dispositivo.currentData() or "auto"
        dev = resolve_device(dev_pref, self.runtime)
        ct_pref = self.cfg_precisao.currentData() or "auto"
        ct = resolve_compute_type(ct_pref, dev)
        lang = self.cfg_idioma.currentData() or None
        return TranscriptionParams(
            model=self.cfg_modelo.currentData() or self.settings.model,
            device=dev,  # type: ignore[arg-type]
            compute_type=ct,
            language=lang if lang else None,
            task=self.cfg_tarefa.currentData() or "transcribe",
            vad_enabled=self.cfg_vad.isChecked(),
            normalize_loudness=self.cfg_normalizar.isChecked(),
            diarize=self.cfg_diarizacao.isChecked(),
            align_words=self.cfg_timestamps_palavra.isChecked(),
            batch_size=self.cfg_lote.value(),
            beam_size=self.cfg_feixe.value(),
        )

    # ════════════════════════════════════════════════════════════════════════
    # Ações
    # ════════════════════════════════════════════════════════════════════════

    @Slot()
    def _ao_adicionar_arquivos(self) -> None:
        arquivos, _ = QFileDialog.getOpenFileNames(
            self,
            "Selecionar Arquivos de Áudio ou Vídeo",
            "",
            "Áudio e Vídeo (*.mp3 *.wav *.m4a *.flac *.ogg *.opus "
            "*.mp4 *.mkv *.mov *.avi *.webm *.ts *.aac *.wma);;Todos (*.*)",
        )
        if arquivos:
            self._adicionar_por_caminhos(arquivos)

    def _adicionar_por_caminhos(self, caminhos: list[str]) -> None:
        if not self.runtime.ffmpeg_available:
            QMessageBox.critical(
                self,
                "FFmpeg não encontrado",
                "O FFmpeg é necessário para processar mídia.\n\n"
                "Instale com:\n    winget install yt-dlp.FFmpeg",
            )
            return
        params = self._construir_params()
        self.abas.setCurrentIndex(0)
        for c in caminhos:
            job = self.queue.submit(c, params)
            self._adicionar_linha(job.id, Path(c).name)
            self._log(f"📥  Enfileirado: {Path(c).name}  (job {job.id[:8]})")

    @Slot()
    def _ao_cancelar_selecionado(self) -> None:
        for lin in {i.row() for i in self.tabela.selectedIndexes()}:
            jid = self._jobid_da_linha(lin)
            if jid and self.queue.cancel(jid):
                self._marcar_cancelando(jid)
                self._log(f"⏹  Cancelamento solicitado: job {jid[:8]}")

    @Slot()
    def _ao_exportar_selecionado(self) -> None:
        linhas = {i.row() for i in self.tabela.selectedIndexes()}
        if not linhas:
            QMessageBox.information(self, "Exportar", "Selecione um job concluído na lista.")
            return
        lin = next(iter(linhas))
        si = self.tabela.item(lin, _COL_STATUS)
        jid = self._jobid_da_linha(lin)
        if not jid or si is None:
            return
        if si.data(Qt.ItemDataRole.UserRole) != JobStatus.COMPLETED.value:
            QMessageBox.information(
                self,
                "Exportar",
                f"O job ainda não foi concluído (status: {si.text()}).\n"
                "Aguarde o término da transcrição.",
            )
            return
        self._exportar_job(jid)

    @Slot()
    def _ao_abrir_pasta_exportacoes(self) -> None:
        self.settings.exports_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.settings.exports_dir)))

    @Slot()
    def _ao_abrir_manual(self) -> None:
        manual = Path(__file__).parent.parent.parent / "MANUAL.md"
        if manual.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(manual)))
        else:
            QDesktopServices.openUrl(
                QUrl("https://github.com/ddcsilva/TranscreveAI/blob/master/MANUAL.md")
            )

    @Slot()
    def _ao_sobre(self) -> None:
        QMessageBox.about(
            self,
            "Sobre o TranscreveAI",
            f"<h2>TranscreveAI v{__version__}</h2>"
            "<p>Transcrição local por padrão. Serviços em nuvem exigem autorização.</p>"
            "<p><b>Stack:</b> PySide6 · faster-whisper · CTranslate2 · FFmpeg · SQLite</p>"
            f"<p><b>Dados em:</b> <code>{escape(str(self.settings.data_dir))}</code></p>",
        )

    def _menu_contexto_tabela(self, pos) -> None:
        lin = self.tabela.rowAt(pos.y())
        if lin < 0:
            return
        jid = self._jobid_da_linha(lin)
        if not jid:
            return
        si = self.tabela.item(lin, _COL_STATUS)
        status = si.data(Qt.ItemDataRole.UserRole) if si else ""
        menu = QMenu(self)
        if status == JobStatus.COMPLETED.value:
            a = menu.addAction("💾  Exportar transcrição…")
            a.triggered.connect(lambda: self._exportar_job(jid))
            a = menu.addAction("📋  Copiar texto completo")
            a.triggered.connect(lambda: self._copiar_transcricao(jid))
            menu.addSeparator()
        if status in (JobStatus.PENDING.value, JobStatus.RUNNING.value):
            a = menu.addAction("⏹  Cancelar job")
            a.triggered.connect(lambda: self.queue.cancel(jid) and self._marcar_cancelando(jid))
        a = menu.addAction("🗑  Remover da lista")
        a.triggered.connect(lambda: self._remover_linha(lin))
        menu.exec(self.tabela.viewport().mapToGlobal(pos))

    def _ao_selecao_mudou(self, *_) -> None:
        tem = bool(self.tabela.selectedIndexes())
        self.btn_cancelar.setEnabled(
            tem
            and any(
                self.tabela.item(i.row(), _COL_STATUS).data(Qt.ItemDataRole.UserRole)
                in (JobStatus.PENDING.value, JobStatus.RUNNING.value)
                for i in self.tabela.selectedIndexes()
                if self.tabela.item(i.row(), _COL_STATUS)
            )
        )
        pode_exp = any(
            (self.tabela.item(lin, _COL_STATUS) or QTableWidgetItem()).data(
                Qt.ItemDataRole.UserRole
            )
            == JobStatus.COMPLETED.value
            for lin in {i.row() for i in self.tabela.selectedIndexes()}
        )
        self.btn_exportar.setEnabled(pode_exp)

    # ════════════════════════════════════════════════════════════════════════
    # Exportação
    # ════════════════════════════════════════════════════════════════════════

    def _exportar_job(self, job_id: str) -> None:
        self._exportar_sessao("batch", job_id)

    def _exportar_sessao(self, tipo: str, session_id: str) -> None:
        from contextlib import closing

        from app.database.session_service import SessionService
        from app.exports import export

        try:
            with closing(SessionService()) as service:
                resultado = service.build_result(tipo, session_id)
        except (ValueError, sqlite3.Error) as exc:
            QMessageBox.warning(self, "Exportar", str(exc))
            return
        if not resultado.segments:
            QMessageBox.warning(self, "Exportar", "Nenhum segmento finalizado nesta sessão.")
            return

        nome = Path(resultado.media.path).stem
        dlg = _DialogExportarFormatos(nome, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        formatos = dlg.formatos_selecionados()
        if not formatos:
            return
        pasta = QFileDialog.getExistingDirectory(
            self, "Escolha a pasta de exportação", str(self.settings.exports_dir)
        )
        if not pasta:
            return
        subpasta = Path(pasta) / (f"{nome}_{session_id[:8]}" if tipo == "batch" else nome)
        if subpasta.is_symlink():
            QMessageBox.warning(self, "Exportar", "Escolha uma pasta sem link simbólico.")
            return
        destinos = {fmt: subpasta / f"{nome}.{fmt}" for fmt in formatos}
        if (
            any(p.exists() for p in destinos.values())
            and QMessageBox.question(
                self,
                "Substituir arquivos?",
                "Substituir os arquivos existentes na pasta de destino?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            for fmt, destino in destinos.items():
                export(resultado, fmt, destino)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Não foi possível exportar", str(exc))
            return
        lista = "\n".join(p.name for p in destinos.values())
        QMessageBox.information(self, "Exportação concluída", f"{subpasta}\n\n{lista}")
        self._log(f"Exportação concluída em {subpasta}")

    def _copiar_transcricao(self, job_id: str) -> None:
        from contextlib import closing

        from app.database.session_service import SessionService

        with closing(SessionService()) as svc:
            try:
                segs = svc.get_session_detail("batch", job_id).segments
            except ValueError:
                return
        if segs:
            texto = " ".join(seg.text.strip() for seg in segs if seg.text.strip())
            QApplication.clipboard().setText(texto)
            self._log(f"📋  Transcrição copiada ({len(texto)} caracteres)")

    def _remover_linha(self, lin: int) -> None:
        jid = self._jobid_da_linha(lin)
        if jid:
            self._linha_por_job.pop(jid, None)
        self.tabela.removeRow(lin)
        self._linha_por_job = {}
        for r in range(self.tabela.rowCount()):
            ji = self.tabela.item(r, _COL_JOBID)
            if ji:
                self._linha_por_job[ji.text()] = r

    # ════════════════════════════════════════════════════════════════════════
    # Signals do Worker
    # ════════════════════════════════════════════════════════════════════════

    @Slot(object)
    def _ao_progresso(self, ev: ProgressEvent) -> None:
        lin = self._linha_por_job.get(ev.job_id)
        if lin is None:
            return
        barra = self.tabela.cellWidget(lin, _COL_PROGRESSO)
        if isinstance(barra, QProgressBar):
            barra.setValue(int(ev.progress * 100))
        etapa = self.tabela.item(lin, _COL_ETAPA)
        if etapa is not None:
            etapa_txt = _ETAPA_PT.get(ev.stage, ev.stage)
            etapa.setText(
                etapa_txt if not ev.message or ev.stage == "done" else f"{etapa_txt} · {ev.message}"
            )
            if ev.stage == "diarizing" and ev.message.startswith("Diarização indisponível"):
                self._log(ev.message)

    @Slot(object)
    def _ao_status(self, ev: JobStatusEvent) -> None:
        lin = self._linha_por_job.get(ev.job_id)
        if lin is None:
            return
        si = self.tabela.item(lin, _COL_STATUS)
        if si is not None:
            si.setText(_STATUS_PT.get(ev.status.value, ev.status.value))
            si.setData(Qt.ItemDataRole.UserRole, ev.status.value)
            cor = {
                JobStatus.PENDING: QColor("#a6adc8"),
                JobStatus.RUNNING: QColor("#89b4fa"),
                JobStatus.COMPLETED: QColor("#a6e3a1"),
                JobStatus.FAILED: QColor("#f38ba8"),
                JobStatus.CANCELLED: QColor("#fab387"),
            }.get(ev.status)
            if cor:
                si.setForeground(cor)
        self._ao_selecao_mudou()
        if ev.status == JobStatus.COMPLETED:
            self.tabela.item(lin, _COL_ETAPA).setText("Salvo no histórico")
            if self.abas.currentWidget() is self._session_history:
                self._session_history.refresh()
            self._atualizar_idioma_duracao(ev.job_id, lin)
            self._log(f"✅  Concluído: job {ev.job_id[:8]}")
            # Auto-insights: dispara pipeline semântico se habilitado
            if getattr(self.settings, "auto_insights", False):
                try:
                    self._session_history.request_auto_insights(ev.job_id, "batch")
                    self._log(f"✨  Auto-insights iniciado para {ev.job_id[:8]}")
                except Exception as exc:  # noqa: BLE001
                    self._log(f"⚠  Auto-insights falhou: {exc}")
        elif ev.status == JobStatus.RUNNING:
            self._log(f"⚙️   Processando: job {ev.job_id[:8]}")
        elif ev.status == JobStatus.CANCELLED:
            self.tabela.item(lin, _COL_ETAPA).setText("Interrompido")
            self._log(f"Transcrição cancelada · {ev.job_id[:8]}")
        elif ev.error:
            self.tabela.item(lin, _COL_ETAPA).setText("Erro")
            self._log(f"❌  Falha job {ev.job_id[:8]}: {ev.error}")
            QMessageBox.critical(
                self, "Falha na Transcrição", f"Job {ev.job_id[:8]}:\n\n{ev.error}"
            )

    @Slot(object)
    def _ao_segmento(self, ev: SegmentEvent) -> None:
        # Eventos batch (do worker) seguem para o painel de transcricao.
        # Eventos realtime têm job_id com prefixo "rt-".
        if not ev.job_id.startswith("rt-"):
            falante = f"{ev.speaker}: " if ev.speaker else ""
            self.painel_transcricao.appendPlainText(
                f"[{ev.start:.1f}s → {ev.end:.1f}s]  {falante}{ev.text.strip()}"
            )
            return

        if not self._pipeline_rt or ev.job_id != self._pipeline_rt.session_id:
            return
        key = (ev.job_id, ev.index)
        prefix = "…" if ev.is_partial else "✓"
        provider = f" <{ev.provider}>" if ev.provider else ""
        linha = f"{prefix} [{ev.start:.1f}s]{provider}  {ev.text.strip()}"

        doc = self.painel_rt.document()
        if key in self._rt_blocos:
            bloco = doc.findBlockByNumber(self._rt_blocos[key])
            if bloco.isValid():
                cursor = self.painel_rt.textCursor()
                cursor.setPosition(bloco.position())
                cursor.select(cursor.SelectionType.BlockUnderCursor)
                # BlockUnderCursor inclui o \n anterior; em bloco 0 nao ha
                cursor.removeSelectedText()
                if self._rt_blocos[key] > 0:
                    cursor.insertText("\n" + linha)
                else:
                    cursor.insertText(linha)
                return
        # Bloco novo
        if doc.isEmpty():
            self.painel_rt.setPlainText(linha)
            self._rt_blocos[key] = 0
        else:
            self.painel_rt.appendPlainText(linha)
            self._rt_blocos[key] = doc.blockCount() - 1

    def _atualizar_idioma_duracao(self, job_id: str, lin: int) -> None:
        try:
            from app.database.connection import get_connection

            r = (
                get_connection()
                .execute(
                    "SELECT j.language, m.duration_sec "
                    "FROM transcription_jobs j JOIN media_files m ON j.media_file_id = m.id "
                    "WHERE j.id = ?",
                    (job_id,),
                )
                .fetchone()
            )
            if not r:
                return
            ii = self.tabela.item(lin, _COL_IDIOMA)
            if ii:
                ii.setText((r["language"] or "—").upper())
            dur = r["duration_sec"]
            di = self.tabela.item(lin, _COL_DURACAO)
            if di and dur:
                di.setText(f"{int(dur) // 60}:{int(dur) % 60:02d}")
        except Exception:  # noqa: BLE001
            log.warning("job_metadata_unavailable", job_id=job_id)

    # ════════════════════════════════════════════════════════════════════════
    # Tempo Real
    # ════════════════════════════════════════════════════════════════════════

    def _rt_source(self):
        self.rt_dispositivo.setEnabled(
            self.rt_fonte.currentData() != "loopback" and self._rt_state == "idle"
        )
        self.rt_feedback.setText("Teste local sem salvar ou transmitir áudio.")

    def _rt_controls(self, state):
        self._rt_state = state
        idle = state == "idle"
        for widget in (self.rt_btn_iniciar, self.rt_fonte, self.rt_perfil, self.rt_probe):
            widget.setEnabled(idle)
        self.rt_btn_parar.setEnabled(state == "running")
        self.rt_btn_exportar.setEnabled(idle and bool(self._last_rt_session_id))
        self.rt_dispositivo.setEnabled(idle and self.rt_fonte.currentData() != "loopback")
        self.rt_record.setEnabled(False)
        if idle:
            self._ao_perfil_mudou()
            if self._close_after_rt:
                QTimer.singleShot(0, self.close)

    def _rt_probe(self):
        from app.realtime.capture import probe_levels

        source = self.rt_fonte.currentData()
        device = self.rt_dispositivo.currentData()
        self._rt_controls("probe")
        self.rt_feedback.setText("Medindo níveis por 3 segundos…")

        def done(levels):
            self.rt_feedback.setText("Picos · " + self._rt_level_text(levels))
            self._rt_controls("idle")

        self._rt_tasks.submit(lambda: probe_levels(source, device), done, self._rt_error)

    @staticmethod
    def _rt_level_text(levels):
        labels = {"mic": "Microfone", "loopback": "Sistema"}
        return "    ".join(f"{labels[k]} {min(100, round(100 * v))}%" for k, v in levels.items())

    def _rt_levels(self):
        rt = self._pipeline_rt
        if not rt or not rt.router:
            return
        if rt.router.disk_error:
            self.rt_feedback.setText(
                "Falha de gravação. Verifique o disco. O reconhecimento continua."
            )
        else:
            state = (
                "Captura parcial"
                if rt.incomplete
                else ("Gravando" if rt.record else "Transcrevendo")
            )
            self.rt_feedback.setText(state + " · " + self._rt_level_text(rt.router.levels))

    def _ao_rt_iniciar(self) -> None:
        from app.database.connection import get_connection
        from app.database.realtime_repo import RealtimeRepository
        from app.providers.base import ProviderError
        from app.realtime.realtime_pipeline import RealtimePipeline
        from app.settings.profiles import Profile, get_profile

        if self._rt_state != "idle":
            return
        fonte = self.rt_fonte.currentData() or "mic"
        disp = self.rt_dispositivo.currentData() if fonte != "loopback" else None
        profile_code = self.rt_perfil.currentData() or self.settings.default_profile
        try:
            cfg = get_profile(profile_code)
            if cfg.allow_cloud and not self.settings.allow_cloud:
                raise ProviderError(
                    "Para enviar áudio ao Deepgram, defina TRANSCREVEAI_ALLOW_CLOUD=true no .env."
                )
            if cfg.allow_cloud:
                resp = QMessageBox.question(
                    self,
                    "Modo Cloud",
                    f"O perfil <b>{cfg.label}</b> envia áudio para a nuvem ({cfg.provider}).\n\n"
                    "Sua sessão será transmitida ao provider. Deseja continuar?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if resp != QMessageBox.StandardButton.Yes:
                    return
            record = self.rt_record.isChecked()
            if record:
                yes = QMessageBox.StandardButton.Yes
                cancel = QMessageBox.StandardButton.Cancel
                if (
                    QMessageBox.question(
                        self,
                        "Confirmar gravação",
                        f"Salvar o áudio na biblioteca local? Fonte selecionada · {self.rt_fonte.currentText()}. "
                        "A saída do sistema pode incluir outros aplicativos. Confirme que todos autorizaram a gravação.",
                        yes | cancel,
                        cancel,
                    )
                    != yes
                ):
                    return
            self.painel_rt.clear()
            self._rt_blocos = {}
            self._rt_conn = get_connection()
            repo = RealtimeRepository(self._rt_conn)
            params = self._construir_params()
            pipeline = RealtimePipeline(
                params=params,
                on_segment=self._rt_segment.emit,
                source=fonte,
                device=disp,
                profile=Profile(profile_code),
                repository=repo,
                record=record,
            )
            self._pipeline_rt = pipeline
            self._last_rt_session_id = None
            self.rt_record.setChecked(False)
            self._rt_controls("starting")
            self.rt_feedback.setText("Preparando captura…")
            self._rt_tasks.submit(pipeline.start, self._rt_started, self._rt_error)
        except Exception as exc:
            self._rt_error(exc)

    def _rt_started(self, _):
        self._rt_controls("running")
        self._rt_timer.start(150)
        self._rt_levels()
        self._log("Tempo real iniciado.")
        if self._close_after_rt:
            self._ao_rt_parar()

    def _ao_rt_parar(self) -> None:
        if self._rt_state != "running":
            return
        self._rt_timer.stop()
        self._rt_controls("stopping")
        self.rt_feedback.setText("Finalizando… Aguardando as últimas falas.")
        self._rt_tasks.submit(self._pipeline_rt.stop, self._rt_finished, self._rt_error)

    def _rt_reset(self):
        self._rt_timer.stop()
        if self._rt_conn is not None:
            self._rt_conn.close()
            self._rt_conn = None
        self._pipeline_rt = None
        self._session_history.refresh()
        self._rt_controls("idle")

    def _rt_error(self, exc):
        self.rt_feedback.setText("Falha na captura. Confira as fontes e a pasta da biblioteca.")
        QMessageBox.critical(self, "Captura de áudio", str(exc))
        self._rt_reset()

    def _rt_finished(self, status):
        self._last_rt_session_id = self._pipeline_rt.session_id
        message = "Sessão finalizada."
        if status != "finished":
            message = "Sessão parcial. Confira o áudio e a transcrição antes de exportar."
            QMessageBox.warning(self, "Captura parcial", message)
        self.rt_feedback.setText(message)
        self._log(message)
        self._rt_reset()

    @Slot()
    def _ao_rt_exportar(self) -> None:
        if self._last_rt_session_id:
            self._exportar_sessao("realtime", self._last_rt_session_id)

    # ════════════════════════════════════════════════════════════════════════
    # Helpers
    # ════════════════════════════════════════════════════════════════════════

    def _jobid_da_linha(self, lin: int) -> str | None:
        item = self.tabela.item(lin, _COL_JOBID)
        return item.text() if item else None

    def _marcar_cancelando(self, job_id: str) -> None:
        """Atualiza a célula de status imediatamente ao solicitar cancelamento."""
        lin = self._linha_por_job.get(job_id)
        if lin is None:
            return
        si = self.tabela.item(lin, _COL_STATUS)
        if si is not None:
            si.setText("cancelando…")
            si.setForeground(QColor("#fab387"))

    def _adicionar_linha(self, job_id: str, nome: str) -> None:
        lin = self.tabela.rowCount()
        self.tabela.insertRow(lin)
        self.tabela.setItem(lin, _COL_ARQUIVO, QTableWidgetItem(nome))
        self.tabela.setItem(lin, _COL_IDIOMA, QTableWidgetItem("—"))
        self.tabela.setItem(lin, _COL_DURACAO, QTableWidgetItem("—"))
        si = QTableWidgetItem(_STATUS_PT["pending"])
        si.setData(Qt.ItemDataRole.UserRole, "pending")
        si.setForeground(QColor("#a6adc8"))
        self.tabela.setItem(lin, _COL_STATUS, si)
        barra = QProgressBar()
        barra.setRange(0, 100)
        barra.setTextVisible(True)
        barra.setFormat("%p%")
        self.tabela.setCellWidget(lin, _COL_PROGRESSO, barra)
        self.tabela.setItem(lin, _COL_ETAPA, QTableWidgetItem(""))
        self.tabela.setItem(lin, _COL_JOBID, QTableWidgetItem(job_id))
        self._linha_por_job[job_id] = lin

    def _log(self, msg: str) -> None:
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        self.painel_log.appendPlainText(f"[{ts}]  {msg}")

    def _log_boas_vindas(self) -> None:
        rt = self.runtime
        self._log("🚀  TranscreveAI iniciado com sucesso")
        self._log(
            f"🎮  GPU: {rt.cuda_device_name}"
            if rt.cuda_available
            else "💻  GPU não detectada (usando CPU)"
        )
        self._log(
            f"🔧  FFmpeg: {'disponível' if rt.ffmpeg_available else 'NÃO ENCONTRADO — instale: winget install yt-dlp.FFmpeg'}"
        )
        self._log("─" * 55)
        self._log("💡  Arraste arquivos para a tabela ou use Ctrl+O")
        self._log("📖  Manual: menu Ajuda → Abrir Manual…")

    # ════════════════════════════════════════════════════════════════════════
    # Fechamento
    # ════════════════════════════════════════════════════════════════════════

    def closeEvent(self, event) -> None:  # noqa: N802
        if self.thread.isRunning() and not getattr(self, "_closing", False):
            ativos = [
                j for j in self.queue.all() if j.status in (JobStatus.PENDING, JobStatus.RUNNING)
            ]
            if ativos:
                resp = QMessageBox.question(
                    self,
                    "Job em Andamento",
                    f"{len(ativos)} job(s) ainda em processamento.\n\n"
                    "Deseja cancelar e sair mesmo assim?\n"
                    "(Os dados transcritos até agora NÃO serão salvos.)",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if resp == QMessageBox.StandardButton.No:
                    event.ignore()
                    return

        if not getattr(self, "_closing", False):
            self._log("Encerrando TranscreveAI…")
        if self._rt_state != "idle":
            event.ignore()
            self._close_after_rt = True
            self._closing = True
            self._ao_rt_parar()
            return
        # Cancela todos os jobs — sinaliza a pipeline para parar rápido
        for job in self.queue.all():
            self.queue.cancel(job.id)
        self._closing = True
        self.worker.stop()
        self.queue.close()
        self.thread.quit()
        self._probe_thread.quit()
        if self.thread.isRunning() or self._probe_thread.isRunning():
            # Aguarda a chamada nativa em andamento sem encerrar a thread à força.
            self.setEnabled(False)
            self.statusBar().showMessage("Aguardando o encerramento das tarefas…")
            event.ignore()
            QTimer.singleShot(150, self.close)
            return
        self._session_history.close()
        super().closeEvent(event)


# ─── Diálogo de seleção de formatos de exportação ───────────────────────────


class _DialogExportarFormatos(QDialog):
    """Diálogo para escolher quais formatos exportar."""

    _FORMATOS = [
        ("txt", "TXT  — Texto simples (fácil de abrir em qualquer editor)"),
        ("md", "MD   — Markdown com timestamps formatados"),
        ("json", "JSON — Estrutura completa com metadados e timestamps"),
        ("srt", "SRT  — Legendas para VLC, PotPlayer, DaVinci Resolve…"),
        ("vtt", "VTT  — Legendas para web (HTML5 <video>)"),
    ]

    def __init__(self, nome_arquivo: str, parent=None) -> None:
        super().__init__(parent)
        theme = Path(__file__).parent / "styles" / "dark.qss"
        self.setStyleSheet(theme.read_text(encoding="utf-8"))
        self.setWindowTitle("Exportar Transcrição")
        self.setModal(True)
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        titulo = QLabel(f"<b>{nome_arquivo}</b>")
        layout.addWidget(titulo)

        layout.addWidget(QLabel("Selecione os formatos que deseja exportar:"))

        self._cbs: dict[str, QCheckBox] = {}
        for fmt, rotulo in self._FORMATOS:
            cb = QCheckBox(rotulo)
            cb.setChecked(True)
            self._cbs[fmt] = cb
            layout.addWidget(cb)

        layout.addSpacing(4)
        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        btns.button(QDialogButtonBox.StandardButton.Ok).setText("Exportar")
        btns.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def formatos_selecionados(self) -> list[str]:
        return [fmt for fmt, cb in self._cbs.items() if cb.isChecked()]


# ─── Utilitário ──────────────────────────────────────────────────────────────


def _sel_combo(combo: QComboBox, valor: str) -> None:
    """Seleciona o item cujo data() corresponde a `valor`."""
    for i in range(combo.count()):
        if combo.itemData(i) == valor:
            combo.setCurrentIndex(i)
            return
