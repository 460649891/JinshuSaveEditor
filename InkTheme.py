"""Original paper-and-ink visual system for the save editor.

This module is deliberately independent from any other tool's theme: a warm
rice-paper canvas, hairline rules, cinnabar seals, and purpose-built form
controls instead of restyled native widgets.
"""

from __future__ import annotations

import random
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor, QFont, QFontDatabase, QFontMetrics, QIntValidator, QLinearGradient, QPainter,
    QPainterPath, QPen, QRadialGradient,
)
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton,
    QStyle, QStyledItemDelegate, QStyleOptionViewItem, QWidget,
)


PAPER = "#f7f1e3"
PAPER_LIGHT = "#fdf9ef"
PAPER_DEEP = "#efe6d2"
INK = "#26352f"
INK_SOFT = "#45524b"
MUTED = "#7d7767"
GOLD = "#b08b4f"
JADE = "#3c6259"
CINNABAR = "#a2482f"
RULE = "#d8ccb2"

FONTS = {"body": "Microsoft YaHei UI", "song": "SimSun", "calli": "KaiTi", "number": "Consolas"}


def load_fonts(resource_dir: Path):
    """Load the game's fonts when available, otherwise keep system fallbacks."""
    def family(filename, fallback):
        path = Path(resource_dir) / filename
        font_id = QFontDatabase.addApplicationFont(str(path)) if path.is_file() else -1
        families = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
        return families[0] if families else fallback

    FONTS["body"] = family("华文细黑.ttf", "Microsoft YaHei UI")
    FONTS["song"] = family("华文中宋.ttf", "SimSun")
    FONTS["calli"] = family("华文行楷.ttf", "KaiTi")
    FONTS["number"] = family("consola.ttf", "Consolas")


def font(kind="body", size=13, weight=QFont.Weight.Normal, spacing=0.0):
    value = QFont(FONTS[kind])
    value.setPixelSize(max(1, int(round(size))))
    value.setWeight(weight)
    if spacing:
        value.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return value


def stylesheet():
    return f"""
QWidget {{ color: {INK}; font-family: "{FONTS['body']}"; font-size: 13px; }}
QMainWindow, QDialog {{ background: {PAPER}; }}
QLabel {{ background: transparent; }}
QLabel#appTitle {{ font-family: "{FONTS['calli']}"; font-size: 27px; color: {INK}; }}
QLabel#appSub {{ font-family: "{FONTS['body']}"; font-size: 10.5px; color: {MUTED}; }}
QLabel#fileTag {{ font-family: "{FONTS['body']}"; font-size: 12px; color: {MUTED}; }}
QLabel#gearName {{ font-size: 12.5px; color: {INK}; }}
QLabel#paneTitle {{ font-family: "{FONTS['song']}"; font-size: 14px; font-weight: 600; color: {INK}; }}
QLabel#paneCount {{ font-family: "{FONTS['number']}"; font-size: 11px; color: {MUTED}; }}
QLabel#rosterHint {{ font-size: 11.5px; color: {MUTED}; }}
QLabel#fieldLabel {{ font-size: 12px; color: {MUTED}; }}
QLabel#note {{ font-size: 11.5px; color: {MUTED}; }}
QLabel#effectText {{ font-size: 12px; color: {INK_SOFT}; }}
QLabel#emptyTitle {{ font-family: "{FONTS['song']}"; font-size: 17px; color: {INK_SOFT}; }}
QLabel#emptyText {{ font-size: 12px; color: {MUTED}; }}
QLabel#roleName {{ font-family: "{FONTS['calli']}"; font-size: 31px; color: {INK}; }}
QLabel#roleNumber {{ font-family: "{FONTS['number']}"; font-size: 10.5px; color: {MUTED};
                     border: 1px solid {RULE}; border-radius: 2px; padding: 1px 6px; }}
QLabel#roleMeta {{ font-size: 11.5px; color: {MUTED}; }}
QLabel#dialogTitle {{ font-family: "{FONTS['song']}"; font-size: 16px; font-weight: 600; color: {INK}; }}
QLabel#status {{ font-size: 12px; color: {INK_SOFT}; }}
QLabel#hint {{ font-size: 11px; color: {MUTED}; }}

QWidget#rosterPane {{ background: {PAPER_DEEP}; }}
QFrame#divider {{ background: {RULE}; border: none; }}
QFrame#hairline {{ background: {RULE}; border: none; }}
QLineEdit {{ background: {PAPER_LIGHT}; border: 1px solid #cfc2a6; border-radius: 2px;
             padding: 5px 8px; selection-background-color: #e7d3c1; selection-color: {INK}; }}
QLineEdit:hover {{ border-color: #b9a884; }}
QLineEdit:focus {{ border-color: {CINNABAR}; background: #fffdf7; }}

QComboBox {{ background: {PAPER_LIGHT}; border: 1px solid #cfc2a6; border-radius: 2px;
             padding: 4px 24px 4px 8px; min-height: 22px; }}
QComboBox:hover {{ border-color: #b9a884; }}
QComboBox:focus {{ border-color: {CINNABAR}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{ image: none; width: 0; height: 0; }}
QComboBox QAbstractItemView {{ background: {PAPER_LIGHT}; border: 1px solid #c9bc9f;
                               padding: 4px; outline: 0;
                               selection-background-color: #f2e0d2; selection-color: {INK}; }}

QPushButton {{ border: 1px solid #c9bc9f; border-radius: 2px; background: {PAPER_LIGHT};
               color: {INK}; padding: 6px 14px; }}
QPushButton:hover {{ border-color: {CINNABAR}; color: {CINNABAR}; }}
QPushButton[kind="primary"] {{ background: {CINNABAR}; border-color: #8d3b26; color: #fbf3e2; }}
QPushButton[kind="primary"]:hover {{ background: #b2553b; border-color: #b2553b; color: #fffaf0; }}
QPushButton[kind="ghost"] {{ background: transparent; border-color: transparent; color: {JADE};
                             padding: 4px 8px; }}
QPushButton[kind="ghost"]:hover {{ color: {CINNABAR}; background: #f2e8d6; }}
QPushButton[kind="ghost"]:disabled {{ color: #aaa392; background: transparent; }}
QPushButton#stepButton {{ border: none; border-left: 1px solid #e1d7c1; background: transparent;
                          color: {MUTED}; padding: 0; font-family: "{FONTS['number']}"; font-size: 15px; }}
QPushButton#stepButton:hover {{ color: {CINNABAR}; background: #f4ebdc; }}
QPushButton#toggleChip {{ background: {PAPER_LIGHT}; border: 1px solid #cfc2a6; color: {MUTED};
                          padding: 4px 10px; font-size: 11.5px; }}
QPushButton#toggleChip:checked {{ background: #f3e1d3; border-color: {CINNABAR}; color: #8d3b26; }}
QPushButton#toggleChip:disabled {{ color: #aca493; border-style: dashed; background: #f6f0e2; }}

QTableView {{ background: transparent; border: none; outline: 0;
              selection-background-color: transparent; }}
QTableView::item {{ border: none; padding: 0; }}
QHeaderView {{ background: transparent; border: none; }}
QHeaderView::section {{ background: transparent; border: none; }}

QListWidget {{ background: {PAPER_LIGHT}; border: 1px solid #d5c9ad; border-radius: 2px;
               outline: 0; padding: 5px; }}
QListWidget::item {{ padding: 5px 6px; border: none; }}
QListWidget::item:selected {{ background: #f2e0d2; color: {INK}; }}
QListWidget::item:hover:!selected {{ background: #f6efdf; }}

QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 5px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #c7b999; min-height: 30px; border-radius: 2px; }}
QScrollBar::handle:vertical:hover {{ background: #a99070; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QScrollBar:horizontal {{ height: 5px; background: transparent; }}
QScrollBar::handle:horizontal {{ background: #c7b999; border-radius: 2px; }}

QToolTip {{ background: {PAPER_LIGHT}; color: {INK_SOFT}; border: 1px solid #c9bc9f; padding: 6px; }}
QMessageBox {{ background: {PAPER}; }}
"""


class PaperCanvas(QWidget):
    """Warm rice paper with deterministic fibres and a faint ink wash."""

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect()
        gradient = QLinearGradient(0, 0, 0, rect.height())
        gradient.setColorAt(0.0, QColor("#f5efe1"))
        gradient.setColorAt(1.0, QColor("#ece2cd"))
        painter.fillRect(rect, gradient)

        wash = QRadialGradient(QPointF(rect.width() * 0.86, rect.height() * 0.1),
                               max(rect.width(), 320) * 0.6)
        wash.setColorAt(0.0, QColor(60, 98, 89, 22))
        wash.setColorAt(1.0, QColor(60, 98, 89, 0))
        painter.fillRect(rect, wash)
        wash = QRadialGradient(QPointF(rect.width() * 0.08, rect.height() * 0.95),
                               max(rect.width(), 320) * 0.55)
        wash.setColorAt(0.0, QColor(80, 70, 50, 16))
        wash.setColorAt(1.0, QColor(80, 70, 50, 0))
        painter.fillRect(rect, wash)

        rng = random.Random(23)
        for _ in range(520):
            x = rng.uniform(0, rect.width())
            y = rng.uniform(0, rect.height())
            length = rng.uniform(4, 22)
            tint = rng.choice(((120, 100, 70, 9), (255, 255, 255, 15), (90, 80, 60, 7)))
            painter.setPen(QPen(QColor(*tint), 0.8))
            painter.drawLine(QPointF(x, y), QPointF(x + length, y + rng.uniform(-0.6, 0.6)))
        painter.end()


class Sheet(QFrame):
    """A square-edged folio page with a double hairline."""

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.fillRect(rect, QColor("#fbf7ec"))
        painter.setPen(QPen(QColor("#c6b791"), 1))
        painter.drawRect(rect)
        painter.setPen(QPen(QColor(176, 139, 79, 60), 1))
        painter.drawRect(rect.adjusted(3, 3, -3, -3))
        painter.end()


class SectionHeader(QWidget):
    """Cinnabar square, serif title, and a rule that runs to the margin."""

    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.title = title
        self.setFixedHeight(27)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), Qt.BrushStyle.NoBrush)
        mid = self.height() / 2
        painter.fillRect(QRectF(0, mid - 3, 6, 6), QColor(CINNABAR))
        painter.setFont(font("song", 13, QFont.Weight.DemiBold, 1.0))
        painter.setPen(QColor(INK))
        metrics = QFontMetrics(painter.font())
        painter.drawText(QRectF(14, 0, metrics.horizontalAdvance(self.title) + 4, self.height()),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.title)
        start = 20 + metrics.horizontalAdvance(self.title)
        painter.setPen(QPen(QColor(RULE), 1))
        painter.drawLine(QPointF(start, mid), QPointF(self.width(), mid))
        painter.end()


class SealStamp(QWidget):
    """A small cinnabar seal used next to the masthead."""

    def __init__(self, text="校", parent=None):
        super().__init__(parent)
        self.text = text
        self.setFixedSize(34, 34)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(CINNABAR))
        painter.drawRoundedRect(QRectF(1, 1, 32, 32), 2, 2)
        painter.setPen(QColor(176, 139, 79, 120))
        painter.drawRect(QRectF(4.5, 4.5, 25, 25))
        painter.setPen(QColor("#fbf3e2"))
        painter.setFont(font("song", 16, QFont.Weight.Bold))
        painter.drawText(QRectF(0, 0, 34, 34), Qt.AlignmentFlag.AlignCenter, self.text)
        painter.end()


class EmptyMark(QWidget):
    """A restrained ink circle with a scroll line and a cinnabar dot."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(76, 76)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(38, 53, 47, 120), 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QRectF(8, 8, 60, 60))
        path = QPainterPath()
        path.moveTo(28, 26)
        path.lineTo(28, 52)
        path.lineTo(49, 52)
        path.moveTo(34, 32)
        path.lineTo(45, 32)
        path.moveTo(34, 38)
        path.lineTo(45, 38)
        path.moveTo(34, 44)
        path.lineTo(41, 44)
        painter.setPen(QPen(QColor(MUTED), 1.4))
        painter.drawPath(path)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(CINNABAR))
        painter.drawEllipse(QRectF(52, 52, 7, 7))
        painter.end()


class InkButton(QPushButton):
    def __init__(self, text, kind="default", parent=None):
        super().__init__(text, parent)
        self.setProperty("kind", kind)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        if kind == "primary":
            self.setMinimumHeight(32)


class InkCombo(QComboBox):
    """Themed combo that paints its own chevron (no external image)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMaxVisibleItems(18)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(8)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#756c59"), 1.2, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        x = self.width() - 14
        y = self.height() / 2
        painter.drawLine(QPointF(x - 4, y - 2), QPointF(x, y + 2))
        painter.drawLine(QPointF(x, y + 2), QPointF(x + 4, y - 2))
        painter.end()


class InkSpin(QWidget):
    """Plain number field with flat minus/plus steps (no native spin buttons)."""

    valueChanged = Signal(int)

    def __init__(self, maximum=9999, parent=None):
        super().__init__(parent)
        self.minimum = 0
        self.maximum = maximum
        frame = QFrame(self)
        frame.setObjectName("spinFrame")
        row = QHBoxLayout(frame)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.edit = QLineEdit("0")
        self.edit.setValidator(QIntValidator(0, maximum, self))
        self.edit.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.edit.setFixedWidth(58)
        self.edit.setStyleSheet(
            "QLineEdit { border: none; background: transparent; padding: 1px 4px; }")
        minus = QPushButton("−")
        plus = QPushButton("+")
        for button in (minus, plus):
            button.setObjectName("stepButton")
            button.setFixedSize(23, 27)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        minus.clicked.connect(lambda: self.setValue(self.value() - 1))
        plus.clicked.connect(lambda: self.setValue(self.value() + 1))
        row.addWidget(minus)
        row.addWidget(self.edit)
        row.addWidget(plus)
        frame.setStyleSheet(
            "QFrame#spinFrame { background: #fdf9ef; border: 1px solid #cfc2a6; border-radius: 2px; }")
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(frame)
        self.setFixedHeight(29)
        self.edit.textChanged.connect(self._emit)

    def _emit(self, *_):
        self.valueChanged.emit(self.value())

    def _clamp(self):
        self.setValue(self.value())

    def setRange(self, low, high):
        self.minimum = low
        self.maximum = high
        self.edit.setValidator(QIntValidator(low, high, self))
        self.setValue(self.value())

    def value(self):
        text = self.edit.text().strip()
        if not text:
            return self.minimum
        try:
            return max(self.minimum, min(self.maximum, int(text)))
        except ValueError:
            return self.minimum

    def setValue(self, value):
        value = max(self.minimum, min(self.maximum, int(value)))
        text = str(value)
        if self.edit.text() != text:
            self.edit.setText(text)

    def setEnabled(self, enabled):
        super().setEnabled(enabled)
        self.edit.setEnabled(enabled)


class ToggleChip(QPushButton):
    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.setCheckable(True)
        self.setObjectName("toggleChip")
        self.setCursor(Qt.CursorShape.PointingHandCursor)


class Hairline(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("hairline")
        self.setFixedHeight(1)


class RosterDelegate(QStyledItemDelegate):
    """Row painting: pale cinnabar selection, thin left bar, quiet typography."""

    def sizeHint(self, option, index):
        return QSize(0, 30)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index):
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = option.rect
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        if selected:
            painter.fillRect(rect, QColor("#f3e1d2"))
            painter.fillRect(QRectF(rect.left(), rect.top(), 2.5, rect.height()), QColor(CINNABAR))
        elif hovered:
            painter.fillRect(rect, QColor("#f3ecdc"))

        column = index.column()
        value = index.data(Qt.ItemDataRole.DisplayRole)
        text = "" if value is None else str(value)
        margins = (10, 6, 8, 6)
        inner = rect.adjusted(margins[0], margins[1], -margins[2], -margins[3])
        metrics_font = font("body", 12.5) if column == 1 else (
            font("number", 11) if column == 0 else font("body", 11.5))
        if column == 0:
            metrics_font = font("number", 10.5)
            painter.setPen(QColor(MUTED))
            align = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        elif column == 2:
            painter.setPen(QColor(MUTED))
            align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        else:
            painter.setPen(QColor(INK))
            align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        painter.setFont(metrics_font)
        metrics = QFontMetrics(metrics_font)
        elided = metrics.elidedText(text, Qt.TextElideMode.ElideRight, inner.width())
        painter.drawText(inner, align, elided)
        painter.restore()


class RosterHeader(QHeaderView):
    """Hairline header with small muted labels; no heavy band."""

    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setSectionsClickable(True)
        self.setSortIndicatorShown(False)
        self.setFixedHeight(26)

    def paintSection(self, painter, rect, logical_index):
        painter.save()
        painter.fillRect(rect, QColor("#efe6d2"))
        painter.setPen(QColor(38, 53, 47, 30))
        painter.drawLine(rect.bottomLeft(), rect.bottomRight())
        labels = ("编号", "姓名", "称号")
        text = labels[logical_index] if 0 <= logical_index < len(labels) else ""
        painter.setFont(font("song", 10.5, QFont.Weight.DemiBold))
        painter.setPen(QColor(MUTED))
        align = Qt.AlignmentFlag.AlignRight if logical_index == 0 else Qt.AlignmentFlag.AlignLeft
        painter.drawText(rect.adjusted(8, 0, -8, 0), align | Qt.AlignmentFlag.AlignVCenter, text)
        painter.restore()


def stats_label(text, style="note", wrap=False):
    label = QLabel(text)
    label.setObjectName(style)
    label.setWordWrap(wrap)
    return label
