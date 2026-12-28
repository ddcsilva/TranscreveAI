"""Lista única de sessões: arquivos na fila, em andamento e já transcritos, e gravações."""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import (
    QAbstractListModel,
    QModelIndex,
    QPersistentModelIndex,
    QRectF,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import QFontMetricsF, QPainter
from PySide6.QtWidgets import QListView, QStyle, QStyledItemDelegate

from app.core.events import SegmentEvent
from app.database.session_service import SessionRow
from app.ui import formatting
from app.ui.theme import theme
from app.ui.widgets.controls import swipe

Key = tuple[str, str]  # (source_type, source_id)
ROW = Qt.ItemDataRole.UserRole
_ACTIVE = ("pending", "running", "cancelling")


@dataclass
class LiveJob:
    """Estado de uma tarefa nesta execução. O banco só recebe o começo e o fim."""

    row: SessionRow
    status: str = "pending"
    stage: str = "queued"
    message: str = ""
    progress: float = 0.0
    segments: list[SegmentEvent] = field(default_factory=list)

    @property
    def active(self) -> bool:
        return self.status in _ACTIVE

    @property
    def caption(self) -> str:
        if self.status == "cancelling":
            return "Cancelando"
        if self.status == "pending":
            return "Na fila"
        return f"{formatting.STAGES.get(self.stage, 'Processando')}, {round(self.progress * 100)}%"


def key_of(row: SessionRow) -> Key:
    return row.source_type, row.source_id


class SessionListModel(QAbstractListModel):
    """Itens são o nome de um grupo de datas ou uma sessão."""

    def __init__(self) -> None:
        super().__init__()
        self._items: list[str | SessionRow] = []
        self.jobs: dict[str, LiveJob] = {}

    def set_rows(self, rows: list[SessionRow]) -> None:
        self.beginResetModel()
        self._items = []
        group = None
        for row in rows:
            job = self.job(row)
            started = formatting.parse_time(row.started_at)
            name = "Em andamento" if job and job.active else formatting.day_group(started)
            if name != group:
                self._items.append(name)
                group = name
            self._items.append(row)
        self.endResetModel()

    @property
    def rows(self) -> list[SessionRow]:
        return [item for item in self._items if isinstance(item, SessionRow)]

    def job(self, row: SessionRow) -> LiveJob | None:
        return self.jobs.get(row.source_id) if row.source_type == "batch" else None

    def index_of(self, key: Key | None) -> QModelIndex:
        for i, item in enumerate(self._items):
            if isinstance(item, SessionRow) and key_of(item) == key:
                return self.index(i)
        return QModelIndex()

    def touch(self, key: Key) -> None:
        index = self.index_of(key)
        if index.isValid():
            self.dataChanged.emit(index, index)

    # ── QAbstractListModel ────────────────────────────────────────────────

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex | None = None) -> int:
        return 0 if parent is not None and parent.isValid() else len(self._items)

    def flags(self, index):
        if index.isValid() and isinstance(self._items[index.row()], SessionRow):
            return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        return Qt.ItemFlag.NoItemFlags

    def data(self, index, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        item = self._items[index.row()]
        if role == ROW:
            return item
        if isinstance(item, str):
            return item if role == Qt.ItemDataRole.DisplayRole else None
        title = formatting.session_title(item.source_type, item.title, item.started_at)
        if role == Qt.ItemDataRole.DisplayRole:
            return title
        if role == Qt.ItemDataRole.AccessibleTextRole:
            return f"{title}, {self.caption(item)}"
        if role == Qt.ItemDataRole.ToolTipRole:
            return item.title if item.source_type == "batch" else None
        return None

    def caption(self, row: SessionRow) -> str:
        job = self.job(row)
        if job and job.active:
            return job.caption
        if row.status in ("failed", "cancelled", "partial", "running"):
            return formatting.STATUS[row.status]
        parts = []
        instant = formatting.parse_time(row.started_at)
        if instant and row.source_type == "batch":
            recent = formatting.day_group(instant) in ("Hoje", "Ontem")
            parts.append(f"{instant:%H:%M}" if recent else formatting.when(instant).split(",")[0])
        if row.duration_sec:
            parts.append(formatting.length(row.duration_sec))
        return ", ".join(parts) or formatting.STATUS.get(row.status, row.status)


class _RowDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        return QSize(0, 34 if isinstance(index.data(ROW), str) else 56)

    def paint(self, painter: QPainter, option, index) -> None:
        item = index.data(ROW)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(option.rect).adjusted(8, 0, -8, 0)
        if isinstance(item, str):
            painter.setFont(theme.font(13, 600))
            painter.setPen(theme.color("muted"))
            area.adjust(10, 0, 0, -4)
            painter.drawText(area, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft, item)
            painter.restore()
            return
        model: SessionListModel = index.model()
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        if selected or hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(theme.color("selected" if selected else "sunken"))
            painter.drawRoundedRect(area.adjusted(0, 1, 0, -1), 8, 8)
        job = model.job(item)
        progress = job.progress if job and job.status == "running" else 0.0
        self._title(painter, area.adjusted(10, 7, -10, -28), index.data(), progress)
        painter.setFont(theme.font(13))
        failed = item.status == "failed" and not (job and job.active)
        painter.setPen(theme.color("danger" if failed else "muted"))
        painter.drawText(
            area.adjusted(10, 29, -10, -7),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            model.caption(item),
        )
        painter.restore()

    @staticmethod
    def _title(painter: QPainter, area: QRectF, text: str, progress: float) -> None:
        """O grifo avança sob o nome conforme a transcrição progride."""
        font = theme.font(15, 500)
        metrics = QFontMetricsF(font)
        text = metrics.elidedText(text, Qt.TextElideMode.ElideMiddle, area.width())
        align = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        painter.setFont(font)
        painter.setPen(theme.color("text"))
        painter.drawText(area, align, text)
        if progress <= 0:
            return
        done = QRectF(area)
        done.setWidth(max(4.0, metrics.horizontalAdvance(text) * progress))
        painter.save()
        swipe(painter, done, theme.color("marker"))
        painter.setClipRect(done)
        painter.setPen(theme.color("on_marker"))
        painter.drawText(area, align, text)
        painter.restore()


class SessionList(QListView):
    opened = Signal(object)  # Key

    def __init__(self) -> None:
        super().__init__()
        self._model = SessionListModel()
        self._restoring = False
        self.setModel(self._model)
        self.setItemDelegate(_RowDelegate(self))
        self.setMouseTracking(True)
        self.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.setAccessibleName("Sessões")
        self.selectionModel().currentChanged.connect(self._current_changed)
        theme.changed.connect(self.viewport().update)

    @property
    def sessions(self) -> SessionListModel:
        return self._model

    def _current_changed(self, current: QModelIndex, _previous) -> None:
        row = current.data(ROW) if current.isValid() else None
        if not self._restoring and isinstance(row, SessionRow):
            self.opened.emit(key_of(row))

    def select(self, key: Key | None) -> None:
        """Marca a sessão sem abri-la de novo."""
        self._restoring = True
        try:
            index = self._model.index_of(key)
            if index.isValid():
                self.setCurrentIndex(index)
            else:
                self.clearSelection()
                self.setCurrentIndex(QModelIndex())
        finally:
            self._restoring = False

    def set_rows(self, rows: list[SessionRow], current: Key | None) -> None:
        """Atualiza mantendo a sessão aberta e a posição de rolagem."""
        position = self.verticalScrollBar().value()
        self._restoring = True
        try:
            self._model.set_rows(rows)
        finally:
            self._restoring = False
        self.select(current)
        self.verticalScrollBar().setValue(position)
