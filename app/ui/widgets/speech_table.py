"""Tabela de falas: horário, falante e texto, com o grifo da reprodução e da busca."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFontMetricsF, QPainter, QTextLayout, QTextOption
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QPlainTextEdit,
    QStyle,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
)

from app.database.session_service import fold
from app.ui.formatting import duration
from app.ui.theme import theme
from app.ui.widgets.controls import swipe

TIME, SPEAKER, TEXT = range(3)
_PAD_X, _PAD_Y, _LEADING = 8, 6, 5


def matches(text: str, terms: list[str]) -> list[tuple[int, int]]:
    """Posições dos termos no texto original, sem diferenciar acentos nem maiúsculas."""
    folded, origin = [], []
    for i, char in enumerate(text):
        for piece in fold(char):
            folded.append(piece)
            origin.append(i)
    plain = "".join(folded)
    found = []
    for term in terms:
        start = plain.find(term)
        while term and start >= 0:
            end = start + len(term)
            found.append((origin[start], origin[end - 1] + 1))
            start = plain.find(term, end)
    return found


class _SpeechDelegate(QStyledItemDelegate):
    def __init__(self, table: SpeechTable) -> None:
        super().__init__(table)
        self._table = table
        self.editor = None
        self.closeEditor.connect(self._forget)

    def _font(self, column: int):
        return theme.font(*{TIME: (13, 400), SPEAKER: (14, 600), TEXT: (16, 400)}[column])

    def _layout(self, text: str, column: int, width: float) -> tuple[QTextLayout, float]:
        layout = QTextLayout(text, self._font(column))
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        layout.setTextOption(option)
        layout.beginLayout()
        y = 0.0
        while (line := layout.createLine()).isValid():
            line.setLineWidth(max(20.0, width))
            line.setPosition(QPointF(0, y))
            y += line.height() + _LEADING
        layout.endLayout()
        return layout, y

    def sizeHint(self, _option, index) -> QSize:  # noqa: N802
        width = self._table.columnWidth(index.column())
        if index.column() == TIME:
            return QSize(width, 0)
        _, height = self._layout(index.data() or "", index.column(), width - 2 * _PAD_X)
        return QSize(width, int(height + 2 * _PAD_Y))

    def paint(self, painter: QPainter, option, index) -> None:
        column = index.column()
        painter.save()
        playing = index.row() == self._table.playing
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(option.rect, theme.color("selected"))
        area = QRectF(option.rect).adjusted(_PAD_X, _PAD_Y, -_PAD_X, 0)
        # As três colunas dividem a linha de base da primeira linha do texto.
        base = QFontMetricsF(self._font(TEXT)).ascent()
        area.translate(0, base - QFontMetricsF(self._font(column)).ascent())
        layout, _ = self._layout(index.data() or "", column, area.width())
        painter.setPen(theme.color("muted" if column == TIME else "text"))
        if column != TEXT:
            layout.draw(painter, area.topLeft())
            painter.restore()
            return
        marks = [(0, len(layout.text()))] if playing else matches(layout.text(), self._table.terms)
        layout.draw(painter, area.topLeft())
        self._mark(painter, layout, area.topLeft(), marks)
        painter.restore()

    def _mark(self, painter, layout: QTextLayout, origin: QPointF, marks) -> None:
        """Pinta o traço e repete por cima só as letras cobertas, em tinta escura."""
        for start, end in marks:
            for i in range(layout.lineCount()):
                line = layout.lineAt(i)
                first = max(start, line.textStart())
                last = min(end, line.textStart() + line.textLength())
                if first >= last:
                    continue
                left = line.cursorToX(first)[0]
                right = line.cursorToX(last)[0]
                if last == line.textStart() + line.textLength():
                    right = min(right, line.naturalTextWidth())
                area = QRectF(
                    origin.x() + left - 2,
                    origin.y() + line.y() - 1,
                    right - left + 4,
                    line.height(),
                )
                painter.save()
                swipe(painter, area, theme.color("marker"))
                painter.setClipRect(area)
                painter.setPen(theme.color("on_marker"))
                layout.draw(painter, origin)
                painter.restore()

    # ── Edição ────────────────────────────────────────────────────────────

    def createEditor(self, parent, option, index):  # noqa: N802
        if index.column() == TEXT:
            editor = QPlainTextEdit(parent)
            editor.setTabChangesFocus(True)
            editor.setFont(self._font(TEXT))
            editor.document().setDocumentMargin(2)
        else:
            editor = super().createEditor(parent, option, index)
        self.editor = editor
        return editor

    def _forget(self, *_) -> None:
        self.editor = None

    def setEditorData(self, editor, index) -> None:  # noqa: N802
        if isinstance(editor, QPlainTextEdit):
            editor.setPlainText(index.data() or "")
            editor.moveCursor(editor.textCursor().MoveOperation.End)
            editor.document().setModified(False)
        else:
            super().setEditorData(editor, index)

    def setModelData(self, editor, model, index) -> None:  # noqa: N802
        if isinstance(editor, QPlainTextEdit):
            if editor.document().isModified():
                model.setData(index, " ".join(editor.toPlainText().split()))
        else:
            super().setModelData(editor, model, index)

    def updateEditorGeometry(self, editor, option, index) -> None:  # noqa: N802
        area = option.rect
        if index.column() == TEXT:
            area.setHeight(max(area.height(), 64))
        else:
            area.setHeight(36)
        editor.setGeometry(area)

    def eventFilter(self, editor, event) -> bool:  # noqa: N802
        # O Qt não encerra a edição de várias linhas com Enter por conta própria.
        if (
            isinstance(editor, QPlainTextEdit)
            and event.type() == QEvent.Type.KeyPress
            and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        ):
            self.finish()
            return True
        return super().eventFilter(editor, event)

    def finish(self) -> None:
        """Confirma a célula em edição, se houver."""
        if editor := self.editor:
            self.commitData.emit(editor)
            self.closeEditor.emit(editor, QStyledItemDelegate.EndEditHint.NoHint)


class SpeechTable(QTableWidget):
    play_requested = Signal(int)  # linha
    toggle_requested = Signal()

    def __init__(self) -> None:
        super().__init__(0, 3)
        self.playing = -1
        self.terms: list[str] = []
        self.editable = True
        self.delegate = _SpeechDelegate(self)
        self.setItemDelegate(self.delegate)
        self.setAccessibleName("Falas")
        self.horizontalHeader().hide()
        self.horizontalHeader().setMinimumSectionSize(40)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.horizontalHeader().setSectionResizeMode(TEXT, QHeaderView.ResizeMode.Stretch)
        self.verticalHeader().hide()
        self.verticalHeader().setMinimumSectionSize(24)
        self.setShowGrid(False)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTabKeyNavigation(False)
        self.setMouseTracking(True)
        self.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
        )
        self.cellClicked.connect(
            lambda row, column: self.play_requested.emit(row) if column == TIME else None
        )
        # Recalcular a cada passo do redimensionamento travaria sessões longas.
        self._relayout = QTimer(self)
        self._relayout.setSingleShot(True)
        self._relayout.setInterval(60)
        self._relayout.timeout.connect(self.resizeRowsToContents)
        theme.changed.connect(self.viewport().update)

    def fill(self, segments) -> None:
        self.playing = -1
        self.blockSignals(True)
        self.setRowCount(0)
        self.setRowCount(len(segments))
        for row, seg in enumerate(segments):
            self._put(row, seg.start_sec, seg.speaker, seg.text)
        self.blockSignals(False)
        last = max((seg.start_sec for seg in segments), default=0)
        self._columns(last, any(seg.speaker for seg in segments))
        self.resizeRowsToContents()
        self.scrollToTop()

    def append(self, start: float, speaker: str | None, text: str) -> None:
        """Fala nova durante a transcrição. Acompanha o fim se a pessoa já estiver nele."""
        bar = self.verticalScrollBar()
        follow = bar.value() >= bar.maximum() - 4
        row = self.rowCount()
        self.blockSignals(True)
        self.insertRow(row)
        self._put(row, start, speaker, text)
        self.blockSignals(False)
        self._columns(start, bool(speaker) or not self.isColumnHidden(SPEAKER))
        self.resizeRowToContents(row)
        if follow:
            self.scrollToBottom()

    def _put(self, row: int, start: float, speaker: str | None, text: str) -> None:
        stamp = QTableWidgetItem(duration(start))
        stamp.setFlags(stamp.flags() & ~Qt.ItemFlag.ItemIsEditable)
        stamp.setToolTip("Ouvir a partir daqui")
        self.setItem(row, TIME, stamp)
        for column, value in ((SPEAKER, speaker or ""), (TEXT, " ".join(text.split("\n")))):
            item = QTableWidgetItem(value)
            if not self.editable:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.setItem(row, column, item)

    def _columns(self, last: float, speakers: bool) -> None:
        """Sem falantes identificados, a coluna de nomes não ocupa espaço."""
        self.setColumnHidden(SPEAKER, not speakers)
        sample = QFontMetricsF(theme.font(13)).horizontalAdvance(duration(last).replace("1", "0"))
        self.setColumnWidth(TIME, int(sample) + 2 * _PAD_X + 6)
        metrics = QFontMetricsF(theme.font(14, 600))
        names = {self.text(row, SPEAKER) for row in range(self.rowCount())}
        widest = max((metrics.horizontalAdvance(name) for name in names), default=0)
        self.setColumnWidth(SPEAKER, int(min(150, max(64, widest + 2 * _PAD_X + 12))))

    def show_speakers(self) -> None:
        self._columns(self._last_start(), True)
        self.resizeRowsToContents()

    def _last_start(self) -> float:
        item = self.item(self.rowCount() - 1, TIME)
        return 0.0 if item is None else 3600.0 * (item.text().count(":") == 2) + 60.0

    def text(self, row: int, column: int = TEXT) -> str:
        return self.item(row, column).text()

    def set_playing(self, row: int) -> None:
        if row == self.playing:
            return
        self.playing = row
        self.viewport().update()
        if row >= 0:
            self.scrollTo(self.model().index(row, TEXT))

    def set_terms(self, terms: list[str]) -> None:
        self.terms = terms
        self.viewport().update()

    def is_editing(self) -> bool:
        return self.state() == QAbstractItemView.State.EditingState

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self._relayout.start()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        over = self.columnAt(event.position().toPoint().x()) == TIME
        self.viewport().setCursor(
            Qt.CursorShape.PointingHandCursor if over else Qt.CursorShape.ArrowCursor
        )
        super().mouseMoveEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if not self.is_editing() and event.key() == Qt.Key.Key_Space:
            self.toggle_requested.emit()
        elif (
            self.editable
            and not self.is_editing()
            and self.currentRow() >= 0
            and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        ):
            self.editItem(self.item(self.currentRow(), TEXT))
        else:
            super().keyPressEvent(event)
