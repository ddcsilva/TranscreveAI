"""Ajustes: o essencial à vista e o restante em Avançado. Tudo é salvo na hora."""

from __future__ import annotations

import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QGridLayout,
    QHBoxLayout,
    QPlainTextEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app import __version__
from app.core.logging import get_logger
from app.core.runtime import RuntimeInfo, resolve_device
from app.ui.formatting import LANGUAGES
from app.ui.store import Store
from app.ui.theme import theme
from app.ui.widgets.controls import ComboBox, Expander, SpinBox, button, label, rule
from app.ui.widgets.library_settings import LibrarySettings

log = get_logger(__name__)

MODELS = [
    ("Turbo, rápido e preciso", "turbo"),
    ("Large v3, o mais preciso", "large-v3"),
    ("Large v2", "large-v2"),
    ("Medium", "medium"),
    ("Small, bom sem placa de vídeo", "small"),
    ("Base", "base"),
    ("Tiny, o mais leve", "tiny"),
    ("Distil large v3, só inglês", "distil-large-v3"),
    ("Distil medium, só inglês", "distil-medium.en"),
]
# O turbo foi treinado sem a tarefa de tradução e devolve o idioma original.
CANNOT_TRANSLATE = ("turbo", "large-v3-turbo", "distil")

INSIGHT_MODELS = [
    ("Qwen3 14B, no Ollama", "ollama", "qwen3:14b"),
    ("Qwen3 8B, no Ollama", "ollama", "qwen3:8b"),
    ("Qwen3 1.7B, no Ollama", "ollama", "qwen3:1.7b"),
    ("Gemini 3.1 Flash Lite, no Google", "gemini", "gemini-3.1-flash-lite"),
    ("Gemini 3 Flash Preview, no Google", "gemini", "gemini-3-flash-preview"),
    ("Gemini 3.1 Pro Preview, no Google", "gemini", "gemini-3.1-pro-preview"),
    ("Gemini 2.5 Flash, no Google", "gemini", "gemini-2.5-flash"),
    ("Gemini 2.5 Flash Lite, no Google", "gemini", "gemini-2.5-flash-lite"),
    ("Gemini 2.5 Pro, no Google", "gemini", "gemini-2.5-pro"),
]


def model_warning(model: str, language: str, task: str) -> str:
    """Combinações que terminam sem erro, mas com o texto errado."""
    if model.startswith("distil") and language not in ("en", ""):
        return "Este modelo só entende inglês. Escolha outro para o idioma selecionado."
    if task == "translate" and model.startswith(CANNOT_TRANSLATE):
        return "Este modelo não traduz: o texto sairia no idioma original."
    return ""


class SettingsPage(QWidget):
    insights_changed = Signal()

    def __init__(self, store: Store) -> None:
        super().__init__()
        self.store = store
        self._controls: dict[str, QWidget] = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        layout.addWidget(scroll)
        page = QWidget()
        outer = QHBoxLayout(page)
        outer.setContentsMargins(32, 28, 32, 36)
        column = QWidget()
        column.setMaximumWidth(720)
        self._layout = QVBoxLayout(column)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(14)
        outer.addWidget(column, 1)
        outer.addStretch(0)
        self._layout.addWidget(label("Ajustes", "title"))
        self._layout.addSpacing(2)
        self._general()
        self._section("Insights")
        self._insights()
        self._section("Gravações e revisões")
        self.library = LibrarySettings()
        self._layout.addWidget(self.library)
        self._section("Diagnóstico")
        self._diagnostics()
        self._layout.addStretch(1)
        scroll.setWidget(page)
        store.changed.connect(self._sync)
        self._check_model()

    # ── Construção ────────────────────────────────────────────────────────

    def _section(self, title: str) -> None:
        self._layout.addSpacing(14)
        self._layout.addWidget(rule())
        self._layout.addSpacing(4)
        self._layout.addWidget(label(title, "section"))

    @staticmethod
    def _row(layout, title: str, control: QWidget, note: str = "") -> None:
        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(2)
        name = label(title)
        name.setBuddy(control)
        control.setAccessibleName(title)
        grid.addWidget(name, 0, 0)
        if note:
            grid.addWidget(label(note, "small", wrap=True), 1, 0)
            control.setAccessibleDescription(note)
        control.setMinimumWidth(270)
        grid.addWidget(control, 0, 1, 2 if note else 1, 1, Qt.AlignmentFlag.AlignVCenter)
        grid.setColumnStretch(0, 1)
        layout.addLayout(grid)

    def _combo(self, name: str, options: list[tuple[str, object]]) -> ComboBox:
        combo = ComboBox()
        for title, value in options:
            combo.addItem(title, value)
        combo.select(self.store.get(name))
        combo.currentIndexChanged.connect(lambda _: self.store.set(name, combo.currentData()))
        self._controls[name] = combo
        return combo

    def _spin(self, name: str, low: int, high: int) -> SpinBox:
        spin = SpinBox(low, high)
        spin.setValue(self.store.get(name))
        spin.valueChanged.connect(lambda value: self.store.set(name, value))
        self._controls[name] = spin
        return spin

    def _check(self, layout, name: str, title: str, note: str = "") -> QCheckBox:
        box = QCheckBox(title)
        box.setChecked(self.store.get(name))
        box.toggled.connect(lambda value: self.store.set(name, value))
        self._controls[name] = box
        group = QVBoxLayout()
        group.setSpacing(2)
        group.addWidget(box)
        if note:
            text = label(note, "small", wrap=True)
            text.setContentsMargins(28, 0, 0, 0)
            group.addWidget(text)
            box.setAccessibleDescription(note)
        layout.addLayout(group)
        return box

    def _general(self) -> None:
        layout = self._layout
        languages = [("Detectar", "")] + [(name, code) for code, name in LANGUAGES.items()]
        self._row(
            layout,
            "Idioma do áudio",
            self._combo("language", languages),
            "Escolher o idioma deixa a transcrição mais rápida e precisa.",
        )
        self._row(
            layout,
            "Modelo",
            self._combo("model", list(MODELS)),
            "Na primeira vez, o modelo é baixado e fica guardado no computador.",
        )
        self.warning = QWidget()
        line = QHBoxLayout(self.warning)
        line.setContentsMargins(0, 0, 0, 0)
        self.warning_text = label("", "error", wrap=True)
        line.addWidget(self.warning_text, 1)
        self.use_small = button("Usar o Small", lambda: self.store.set("model", "small"))
        line.addWidget(self.use_small)
        layout.addWidget(self.warning)
        self._check(
            layout,
            "diarize",
            "Separar as vozes",
            "Marca quem fala em cada trecho. Requer o complemento diarization e baixa cerca "
            "de 47 MB no primeiro uso. Tudo é feito neste computador.",
        )
        self._row(
            layout,
            "Aparência",
            self._combo(
                "theme", [("Igual ao sistema", "system"), ("Clara", "light"), ("Escura", "dark")]
            ),
        )
        advanced = Expander("Avançado")
        self.advanced = advanced
        body = QVBoxLayout(advanced.body)
        body.setContentsMargins(4, 4, 0, 0)
        body.setSpacing(14)
        self._row(
            body,
            "Resultado",
            self._combo(
                "task",
                [("No idioma do áudio", "transcribe"), ("Traduzido para inglês", "translate")],
            ),
        )
        self._row(
            body,
            "Processador",
            self._combo(
                "device", [("Automático", "auto"), ("Placa NVIDIA", "cuda"), ("CPU", "cpu")]
            ),
            "Automático usa a placa de vídeo quando ela existe.",
        )
        self._row(
            body,
            "Precisão do cálculo",
            self._combo(
                "compute_type",
                [
                    ("Automática", "auto"),
                    ("float16, padrão na placa", "float16"),
                    ("int8_float16, usa menos memória", "int8_float16"),
                    ("int8, a mais leve", "int8"),
                    ("float32, a mais lenta", "float32"),
                ],
            ),
            "Se faltar memória na placa, use int8_float16.",
        )
        self._row(
            body,
            "Trechos por vez",
            self._spin("batch_size", 1, 64),
            "Mais trechos aceleram e usam mais memória. Reduza para 4 ou 2 se faltar.",
        )
        self._row(
            body,
            "Alternativas avaliadas",
            self._spin("beam_size", 1, 10),
            "Quantas hipóteses o modelo compara (beam). 5 é o padrão, 1 é o mais rápido.",
        )
        self._check(
            body,
            "vad_enabled",
            "Pular os silêncios",
            "Detecta onde há voz antes de transcrever. Recomendado.",
        )
        self._check(
            body,
            "normalize_loudness",
            "Nivelar o volume",
            "Ajuda em gravações muito baixas ou irregulares.",
        )
        self._check(
            body,
            "align_words",
            "Marcar o tempo de cada palavra",
            "Incluído na exportação em dados. Deixa a transcrição mais lenta.",
        )
        body.addWidget(
            button("Restaurar padrões", self.restore), alignment=Qt.AlignmentFlag.AlignLeft
        )
        layout.addWidget(advanced)

    def _insights(self) -> None:
        settings = self.store.settings
        self.llm = ComboBox()
        for title, provider, model in INSIGHT_MODELS:
            self.llm.addItem(title, (provider, model))
        provider = settings.llm_provider
        current = settings.gemini_model if provider == "gemini" else settings.ollama_model
        index = next(
            (i for i in range(self.llm.count()) if self.llm.itemData(i) == (provider, current)), -1
        )
        if index < 0:
            self.llm.addItem(f"{current}, {provider}", (provider, current))
            index = self.llm.count() - 1
        self.llm.setCurrentIndex(index)
        self.llm.currentIndexChanged.connect(self._llm_changed)
        self._row(self._layout, "Modelo de IA", self.llm)
        self.llm_note = label("", "small", wrap=True)
        self._layout.addWidget(self.llm_note)
        self._describe_llm()
        self._check(
            self._layout,
            "auto_insights",
            "Gerar insights ao terminar cada arquivo",
        )

    def _diagnostics(self) -> None:
        self.runtime_text = label("Verificando o computador…", wrap=True)
        self.runtime_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._layout.addWidget(self.runtime_text)
        log_box = Expander("Atividade")
        body = QVBoxLayout(log_box.body)
        body.setContentsMargins(4, 0, 0, 0)
        self.activity = QPlainTextEdit()
        self.activity.setReadOnly(True)
        self.activity.setMaximumBlockCount(3000)
        self.activity.setFixedHeight(200)
        self.activity.setPlaceholderText("O que acontecer nesta execução aparece aqui.")
        self.activity.setAccessibleName("Atividade")
        body.addWidget(self.activity)
        self._layout.addWidget(log_box)
        line = QHBoxLayout()
        line.setSpacing(8)
        line.addWidget(button("Copiar diagnóstico", self._copy_diagnostics, icon="copy"))
        line.addWidget(button("Abrir registros", self._open_logs, icon="folder"))
        line.addStretch(1)
        self._layout.addLayout(line)

    # ── Comportamento ─────────────────────────────────────────────────────

    def _sync(self, name: str) -> None:
        """Mantém a tela igual ao que foi salvo, venha a mudança de onde vier."""
        control = self._controls.get(name)
        value = self.store.get(name)
        if isinstance(control, ComboBox) and control.currentData() != value:
            control.select(value)
        elif isinstance(control, QCheckBox):
            control.setChecked(value)
        elif isinstance(control, SpinBox):
            control.setValue(value)
        if name == "theme":
            theme.set_mode(value)
        elif name in ("model", "language", "task"):
            self._check_model()

    def _check_model(self) -> None:
        text = model_warning(
            self.store.get("model"), self.store.get("language"), self.store.get("task")
        )
        self.warning_text.setText(text)
        self.warning.setVisible(bool(text))

    def restore(self) -> None:
        self.store.reset()

    def _llm_changed(self, index: int) -> None:
        provider, model = self.llm.itemData(index)
        settings = self.store.settings
        settings.llm_provider = provider
        if provider == "ollama":
            settings.ollama_model = model
        else:
            settings.gemini_model = model
        self._describe_llm()
        self.insights_changed.emit()
        try:
            from dotenv import set_key

            env_file = str(Path.cwd() / ".env")
            set_key(env_file, "TRANSCREVEAI_LLM_PROVIDER", provider)
            name = "OLLAMA_MODEL" if provider == "ollama" else "GEMINI_MODEL"
            set_key(env_file, f"TRANSCREVEAI_{name}", model)
        except Exception as exc:  # noqa: BLE001
            log.warning("llm_choice_not_saved", error=str(exc))
            self.llm_note.setText(f"A escolha vale só até fechar o aplicativo. {exc}")

    def _describe_llm(self) -> None:
        settings = self.store.settings
        if settings.llm_provider == "ollama":
            text = f"O texto é analisado pelo Ollama em {settings.ollama_base_url}."
        elif not settings.allow_cloud:
            text = "A nuvem está bloqueada. Para usar o Gemini, defina TRANSCREVEAI_ALLOW_CLOUD=true no .env."
        elif not settings.gemini_api_key:
            text = "Falta a chave GEMINI_API_KEY no .env."
        else:
            text = "O texto das sessões analisadas é enviado ao Google."
        self.llm_note.setText(text)

    def set_runtime(self, runtime: RuntimeInfo) -> None:
        device = resolve_device(self.store.get("device"), runtime)
        gpu = runtime.cuda_device_name if runtime.cuda_available else "nenhuma compatível"
        lines = [
            f"Placa de vídeo: {gpu}",
            f"Transcrição em: {'placa de vídeo' if device == 'cuda' else 'CPU'}",
            f"FFmpeg: {'instalado' if runtime.ffmpeg_available else 'não encontrado'}",
            f"Dados em: {self.store.settings.data_dir}",
            f"Versão: {__version__}",
        ]
        self.runtime_text.setText("\n".join(lines))

    def log(self, text: str) -> None:
        self.activity.appendPlainText(f"{datetime.datetime.now():%H:%M:%S}  {text}")

    def _copy_diagnostics(self) -> None:
        QApplication.clipboard().setText(
            f"{self.runtime_text.text()}\n\n{self.activity.toPlainText()}"
        )

    def _open_logs(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.store.settings.logs_dir)))
