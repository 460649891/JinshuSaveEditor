"""Paper-and-ink save editor UI for Jinshu Hongyan Lu V5.60C."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QScrollArea,
    QTableView,
    QVBoxLayout,
    QWidget,
)

import InkTheme as ui
import JinshuSaveEditor as save
from game_data import GameTables, Talent, TitleEffect, find_game_root


REQ_LABELS = {
    0x78: "需内力",
    0x7A: "需攻击",
    0x7C: "需轻功",
    0x7E: "需用毒",
    0x80: "需医疗",
    0x82: "需解毒",
    0x84: "需拳掌",
    0x86: "需御剑",
    0x88: "需兵器",
    0x8A: "需指腿",
    0x8C: "需暗毒",
    0x8E: "需资质",
}
ENERGY_LABELS = {"-1": "不限", "0": "阳", "1": "阴", "2": "调和", "3": "特殊"}


def label(text="", style="", wrap=False):
    widget = QLabel(text)
    if style:
        widget.setObjectName(style)
    widget.setWordWrap(wrap)
    return widget


def field_label(text):
    widget = label(text, "fieldLabel")
    widget.setFixedWidth(58)
    return widget


class RosterModel(QAbstractTableModel):
    HEADERS = ("编号", "姓名", "称号")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[tuple[int, str, str]] = []

    def set_rows(self, rows):
        self.beginResetModel()
        self.rows = list(rows)
        self.endResetModel()

    def role_id(self, row):
        return self.rows[row][0]

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else 3

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.HEADERS[section]
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        column = index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            return row[column]
        if role == Qt.ItemDataRole.TextAlignmentRole:
            align = Qt.AlignmentFlag.AlignRight if column == 0 else Qt.AlignmentFlag.AlignLeft
            return int(align | Qt.AlignmentFlag.AlignVCenter)
        if role == Qt.ItemDataRole.UserRole:
            return row[0]
        return None


class RosterFilter(QSortFilterProxyModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.query = ""

    def set_query(self, query):
        self.query = query.strip().casefold()
        self.invalidateFilter()

    def filterAcceptsRow(self, source_row, source_parent):
        if not self.query:
            return True
        model = self.sourceModel()
        text = " ".join(
            str(model.index(source_row, column, source_parent).data() or "")
            for column in range(model.columnCount())
        ).casefold()
        return self.query in text


def requirement_summary(model, item_id):
    if item_id == save.EMPTY:
        return "无"
    info = model.item_requirements(item_id)
    parts = []
    if info["exclusive"] != save.EMPTY:
        parts.append(f"专属人物 #{info['exclusive']}")
    if info["energy_kind"] != save.EMPTY:
        parts.append("需内力性质 " + ENERGY_LABELS.get(str(info["energy_kind"]), str(info["energy_kind"])))
    if info["sect"] != save.EMPTY:
        parts.append(f"需门派 #{info['sect']}")
    for offset, name in REQ_LABELS.items():
        value = info.get(offset, 0)
        if value:
            parts.append(f"{name} {value}")
    return "、".join(parts) or "无需求"


def item_unlocked(model, item_id):
    if item_id == save.EMPTY:
        return False
    info = model.item_requirements(item_id)
    return (
        info["exclusive"] == save.EMPTY
        and info["energy_kind"] == save.EMPTY
        and info["sect"] == save.EMPTY
        and all(info.get(offset, 0) == 0 for offset in save.ITEM_REQ_OFFSETS)
    )


def format_effect(effect: TitleEffect):
    if effect.percentages:
        chance = " · ".join(f"{value}%" for value in effect.percentages)
    elif effect.has_chance:
        chance = "含概率"
    else:
        chance = "未发现概率"
    return f"#{effect.id} {effect.name} · {chance}"


class EquipmentDialog(QDialog):
    def __init__(self, parent, model, slot, current, unlock):
        super().__init__(parent)
        self.setWindowTitle(f"选择{save.SLOTS[slot]}")
        self.resize(470, 560)
        self.model = model
        self.slot = slot
        self.current = current
        self.unlock = unlock
        self.choice = current
        self.choice_unlock = unlock

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        sheet = ui.Sheet()
        outer.addWidget(sheet)
        layout = QVBoxLayout(sheet)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(8)

        layout.addWidget(label(f"选择{save.SLOTS[slot]}", "dialogTitle"))
        layout.addWidget(ui.Hairline())

        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索装备名称或编号")
        self.search.setClearButtonEnabled(True)
        layout.addWidget(self.search)

        self.list = QListWidget()
        layout.addWidget(self.list, 1)

        self.requirements = label("—", "note", wrap=True)
        layout.addWidget(self.requirements)
        self.unlock_box = ui.ToggleChip("解除此装备需求")
        self.unlock_box.setChecked(unlock)
        layout.addWidget(self.unlock_box, 0, Qt.AlignmentFlag.AlignLeft)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = ui.InkButton("取消", "ghost")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        confirm = ui.InkButton("确定", "primary")
        confirm.clicked.connect(self.accept)
        buttons.addWidget(confirm)
        layout.addLayout(buttons)

        self.choices = model.equipment(slot)
        self.search.textChanged.connect(self.refill)
        self.list.currentRowChanged.connect(self.preview)
        self.list.itemDoubleClicked.connect(lambda _item: self.accept())
        self.refill()

    def refill(self):
        self.list.clear()
        term = self.search.text().strip().casefold()
        selected_row = 0
        for item_id, name in self.choices:
            text = name if item_id == save.EMPTY else f"{name}  #{item_id}"
            if term and term not in text.casefold():
                continue
            entry = f"{text}    {requirement_summary(self.model, item_id)}"
            self.list.addItem(entry)
            self.list.item(self.list.count() - 1).setData(Qt.ItemDataRole.UserRole, item_id)
            self.list.item(self.list.count() - 1).setToolTip(entry)
            if item_id == self.current:
                selected_row = self.list.count() - 1
        if self.list.count():
            self.list.setCurrentRow(selected_row)

    def preview(self, row):
        if row < 0:
            return
        item_id = self.list.item(row).data(Qt.ItemDataRole.UserRole)
        self.requirements.setText(requirement_summary(self.model, item_id))
        already = item_unlocked(self.model, item_id)
        self.unlock_box.blockSignals(True)
        self.unlock_box.setChecked(already or self.unlock)
        self.unlock_box.setEnabled(item_id != save.EMPTY and not already)
        if already:
            self.unlock_box.setText("该装备没有使用需求")
        else:
            self.unlock_box.setText("解除此装备需求")
        self.unlock_box.blockSignals(False)

    def accept(self):
        row = self.list.currentRow()
        if row >= 0:
            self.choice = self.list.item(row).data(Qt.ItemDataRole.UserRole)
            self.choice_unlock = self.unlock_box.isChecked()
        super().accept()


class CopyTitleDialog(QDialog):
    def __init__(self, parent, model, roles, current_role):
        super().__init__(parent)
        self.setWindowTitle("从其他人物复制称号")
        self.resize(520, 580)
        self.model = model
        self.roles = roles
        self.current_role = current_role
        self.effect_ids = {rid: model.role_details(rid)["title_effect"] for rid, _n, _t in roles}
        self.mode = None
        self.source_role = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        sheet = ui.Sheet()
        outer.addWidget(sheet)
        layout = QVBoxLayout(sheet)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(8)

        layout.addWidget(label("复制称号", "dialogTitle"))
        layout.addWidget(ui.Hairline())

        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索人物姓名、称号或编号")
        self.search.setClearButtonEnabled(True)
        layout.addWidget(self.search)

        self.list = QListWidget()
        layout.addWidget(self.list, 1)
        layout.addWidget(label(
            "复制称号会同时替换显示文字和称号特效；也可以只取用特效编号。", "note", wrap=True))

        buttons = QHBoxLayout()
        cancel = ui.InkButton("取消", "ghost")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        buttons.addStretch(1)
        only_effect = ui.InkButton("仅复制特效")
        only_effect.clicked.connect(lambda: self.finish("effect"))
        buttons.addWidget(only_effect)
        both = ui.InkButton("复制称号与特效", "primary")
        both.clicked.connect(lambda: self.finish("both"))
        buttons.addWidget(both)
        layout.addLayout(buttons)

        self.search.textChanged.connect(self.refill)
        self.list.itemDoubleClicked.connect(lambda _item: self.finish("both"))
        self.refill()

    def refill(self):
        self.list.clear()
        term = self.search.text().strip().casefold()
        for role_id, name, title in self.roles:
            if role_id == self.current_role:
                continue
            if term and term not in f"{role_id} {name} {title}".casefold():
                continue
            effect = self.effect_ids.get(role_id, save.EMPTY)
            entry = f"#{role_id}  {name}  ·  {title or '无称号'}  ·  特效 #{effect}"
            self.list.addItem(entry)
            self.list.item(self.list.count() - 1).setData(Qt.ItemDataRole.UserRole, role_id)
            self.list.item(self.list.count() - 1).setToolTip(entry)
        if self.list.count():
            self.list.setCurrentRow(0)

    def finish(self, mode):
        row = self.list.currentRow()
        if row < 0:
            QMessageBox.information(self, "请选择人物", "请先选择一个人物。")
            return
        self.mode = mode
        self.source_role = self.list.item(row).data(Qt.ItemDataRole.UserRole)
        super().accept()


class SaveEditor(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("金书红颜录 · 存档校订")
        self.setMinimumSize(760, 600)
        self.model: save.GameSave | None = None
        self.path: Path | None = None
        self.tables: GameTables | None = None
        self.role_rows: list[tuple[int, str, str]] = []
        self.role_id: int | None = None
        self.original_signature = None
        self.narrow_roster_open = False
        self.gear_ids = [save.EMPTY] * 3
        self.gear_unlock = [False] * 3
        self._build()
        self.resize_to_screen()
        self._show_empty(True)
        self._enable_editor(False)

    def resize_to_screen(self):
        screen = QApplication.primaryScreen().availableGeometry()
        self.resize(min(900, screen.width() - 80), min(800, screen.height() - 80))

    def _build(self):
        canvas = ui.PaperCanvas()
        self.setCentralWidget(canvas)
        page = QVBoxLayout(canvas)
        page.setContentsMargins(24, 16, 24, 18)
        page.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(10)
        title_box = QVBoxLayout()
        title_box.setSpacing(0)
        title_box.addWidget(label("金书红颜录", "appTitle"))
        title_box.addWidget(label("存档校订 · V5.60C", "appSub"))
        header.addLayout(title_box)
        header.addWidget(ui.SealStamp("校"), 0, Qt.AlignmentFlag.AlignVCenter)
        header.addStretch(1)
        self.save_name = label("未打开存档", "fileTag")
        self.save_name.setMaximumWidth(230)
        header.addWidget(self.save_name, 0, Qt.AlignmentFlag.AlignVCenter)
        open_button = ui.InkButton("打开存档", "primary")
        open_button.clicked.connect(self.open_save)
        header.addWidget(open_button)
        page.addLayout(header)

        self.sheet = ui.Sheet()
        page.addWidget(self.sheet, 1)
        sheet_layout = QHBoxLayout(self.sheet)
        sheet_layout.setContentsMargins(0, 0, 0, 0)
        sheet_layout.setSpacing(0)

        self.roster_card = QWidget()
        self.roster_card.setObjectName("rosterPane")
        self.roster_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.roster_card.setFixedWidth(288)
        roster_layout = QVBoxLayout(self.roster_card)
        roster_layout.setContentsMargins(18, 16, 14, 14)
        roster_layout.setSpacing(8)
        roster_head = QHBoxLayout()
        roster_head.setSpacing(6)
        roster_head.addWidget(label("人物名录", "paneTitle"))
        roster_head.addStretch(1)
        self.roster_count = label("", "paneCount")
        roster_head.addWidget(self.roster_count)
        roster_layout.addLayout(roster_head)

        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索姓名、称号或编号")
        self.search.setClearButtonEnabled(True)
        roster_layout.addWidget(self.search)

        self.roster_model = RosterModel(self)
        self.roster_proxy = RosterFilter(self)
        self.roster_proxy.setSourceModel(self.roster_model)
        self.roster_proxy.setDynamicSortFilter(True)
        self.table = QTableView()
        self.table.setModel(self.roster_proxy)
        self.table.setSortingEnabled(True)
        self.table.setHorizontalHeader(ui.RosterHeader(self.table))
        self.table.horizontalHeader().setSectionResizeMode(0, ui.QHeaderView.ResizeMode.Fixed)
        self.table.horizontalHeader().setSectionResizeMode(1, ui.QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, ui.QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 42)
        self.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setFrameShape(QFrame.Shape.NoFrame)
        self.table.setItemDelegate(ui.RosterDelegate(self.table))
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.setMouseTracking(True)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.viewport().setAutoFillBackground(False)
        roster_layout.addWidget(self.table, 1)

        self.roster_hint = label("打开 .zx5 存档后，人物会列在这里。", "rosterHint", wrap=True)
        roster_layout.addWidget(self.roster_hint)
        sheet_layout.addWidget(self.roster_card, 0)

        divider = QFrame()
        divider.setObjectName("divider")
        divider.setFixedWidth(1)
        sheet_layout.addWidget(divider)

        self.detail_card = QWidget()
        detail_layout = QVBoxLayout(self.detail_card)
        detail_layout.setContentsMargins(20, 14, 18, 12)
        detail_layout.setSpacing(8)

        self.detail_head = QWidget()
        head_layout = QVBoxLayout(self.detail_head)
        head_layout.setContentsMargins(0, 0, 0, 0)
        head_layout.setSpacing(2)
        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        self.roster_toggle = ui.InkButton("名录", "ghost")
        self.roster_toggle.clicked.connect(self.toggle_roster)
        self.roster_toggle.hide()
        name_row.addWidget(self.roster_toggle, 0, Qt.AlignmentFlag.AlignVCenter)
        self.character = label("人物卷宗", "roleName")
        self.character.setMinimumHeight(44)
        name_row.addWidget(self.character, 1)
        self.role_badge = label("", "roleNumber")
        name_row.addWidget(self.role_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        head_layout.addLayout(name_row)
        self.subtitle = label("", "roleMeta")
        head_layout.addWidget(self.subtitle)
        detail_layout.addWidget(self.detail_head)

        self.detail_rule = ui.Hairline()
        detail_layout.addWidget(self.detail_rule)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.viewport().setAutoFillBackground(False)
        sheet = QWidget()
        sheet_layout_content = QVBoxLayout(sheet)
        sheet_layout_content.setContentsMargins(0, 2, 2, 8)
        sheet_layout_content.setSpacing(0)
        self.scroll.setWidget(sheet)
        detail_layout.addWidget(self.scroll, 1)
        self._build_title_section(sheet_layout_content)
        self._build_talent_section(sheet_layout_content)
        self._build_hp_section(sheet_layout_content)
        self._build_gear_section(sheet_layout_content)
        sheet_layout_content.addStretch(1)

        self.empty_state = QWidget()
        empty_layout = QVBoxLayout(self.empty_state)
        empty_layout.setContentsMargins(0, 0, 0, 0)
        empty_layout.setSpacing(10)
        empty_layout.addStretch(1)
        empty_layout.addWidget(ui.EmptyMark(), 0, Qt.AlignmentFlag.AlignHCenter)
        empty_layout.addWidget(label("卷宗未启", "emptyTitle"), 0, Qt.AlignmentFlag.AlignHCenter)
        empty_layout.addWidget(
            label("打开存档后，从名录中择一人物开卷。", "emptyText"), 0,
            Qt.AlignmentFlag.AlignHCenter)
        empty_layout.addStretch(1)
        detail_layout.addWidget(self.empty_state, 1)

        footer = QWidget()
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(0, 6, 0, 0)
        footer_layout.setSpacing(6)
        footer_layout.addWidget(ui.Hairline())
        action_row = QHBoxLayout()
        action_row.setSpacing(10)
        messages = QVBoxLayout()
        messages.setSpacing(1)
        self.status = label("请选择一个 .zx5 存档。", "status", wrap=True)
        self.hint = label("所有改动只写存档；覆盖时会自动备份原档。", "hint", wrap=True)
        messages.addWidget(self.status)
        messages.addWidget(self.hint)
        action_row.addLayout(messages, 1)
        self.save_as_button = ui.InkButton("另存为…", "primary")
        self.save_as_button.clicked.connect(lambda: self.save(False))
        action_row.addWidget(self.save_as_button)
        self.overwrite_button = ui.InkButton("覆盖原档")
        self.overwrite_button.clicked.connect(lambda: self.save(True))
        action_row.addWidget(self.overwrite_button)
        footer_layout.addLayout(action_row)
        detail_layout.addWidget(footer)

        sheet_layout.addWidget(self.detail_card, 1)

        self.search.textChanged.connect(self.roster_proxy.set_query)
        self.table.selectionModel().selectionChanged.connect(self._roster_selected)

    def _add_section(self, layout, title):
        layout.addSpacing(8)
        layout.addWidget(ui.SectionHeader(title))
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 6, 0, 10)
        body_layout.setSpacing(6)
        layout.addWidget(body)
        return body_layout

    def _note(self, body, text="", style="note"):
        row = QHBoxLayout()
        row.addSpacing(66)
        note = label(text, style, wrap=True)
        row.addWidget(note, 1)
        body.addLayout(row)
        return note

    def _build_title_section(self, layout):
        body = self._add_section(layout, "称号")
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(field_label("显示称号"))
        self.title_edit = QLineEdit()
        self.title_edit.setMaxLength(5)
        self.title_edit.setPlaceholderText("最多 5 个汉字")
        row.addWidget(self.title_edit, 1)
        self.copy_button = ui.InkButton("复制", "ghost")
        self.copy_button.clicked.connect(self.copy_title)
        row.addWidget(self.copy_button)
        body.addLayout(row)

        effect_row = QHBoxLayout()
        effect_row.setSpacing(8)
        effect_row.addWidget(field_label("称号特效"))
        self.effect_filter = ui.InkCombo()
        self.effect_filter.setFixedWidth(102)
        self.effect_filter.addItem("全部", "all")
        self.effect_filter.addItem("未发现概率", "plain")
        self.effect_filter.addItem("含概率", "chance")
        self.effect_filter.currentIndexChanged.connect(self.rebuild_effects)
        effect_row.addWidget(self.effect_filter)
        self.effect_combo = ui.InkCombo()
        self.effect_combo.currentIndexChanged.connect(self.update_effect_desc)
        effect_row.addWidget(self.effect_combo, 1)
        body.addLayout(effect_row)

        self.effect_desc = self._note(body)
        self.effect_note = self._note(
            body,
            "替换特效只改存档编号，不改变游戏内硬编码的概率判定。"
            "“未发现概率”仅指说明文字里没有百分比或几率，不代表必定触发。",
        )

    def _build_talent_section(self, layout):
        body = self._add_section(layout, "天赋")
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(field_label("天赋"))
        self.talent_combo = ui.InkCombo()
        self.talent_combo.currentIndexChanged.connect(self.update_talent_desc)
        row.addWidget(self.talent_combo, 1)
        self.talent_custom = QLineEdit()
        self.talent_custom.setPlaceholderText("编号")
        self.talent_custom.setMaximumWidth(70)
        row.addWidget(self.talent_custom)
        apply_button = ui.InkButton("应用", "ghost")
        apply_button.clicked.connect(self.apply_custom_talent)
        self.talent_apply = apply_button
        row.addWidget(apply_button)
        body.addLayout(row)
        self.talent_desc = self._note(body, style="effectText")

    def _build_hp_section(self, layout):
        body = self._add_section(layout, "生命")
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(label("当前生命", "fieldLabel"))
        self.hp = ui.InkSpin(save.HP_LIMIT)
        row.addWidget(self.hp)
        row.addSpacing(18)
        row.addWidget(label("生命上限", "fieldLabel"))
        self.maximum = ui.InkSpin(save.HP_LIMIT)
        row.addWidget(self.maximum)
        row.addStretch(1)
        body.addLayout(row)

    def _build_gear_section(self, layout):
        body = self._add_section(layout, "装备")
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(1, 1)
        self.gear_name_labels = []
        self.gear_checks = []
        self.gear_choose = []
        for slot, slot_name in enumerate(save.SLOTS):
            slot_label = label(slot_name, "fieldLabel")
            slot_label.setFixedWidth(36)
            grid.addWidget(slot_label, slot, 0)
            name_label = label("—", "gearName", wrap=True)
            self.gear_name_labels.append(name_label)
            grid.addWidget(name_label, slot, 1)
            choose = ui.InkButton("选择", "ghost")
            choose.clicked.connect(lambda _checked=False, index=slot: self.choose_gear(index))
            self.gear_choose.append(choose)
            grid.addWidget(choose, slot, 2)
            check = ui.ToggleChip("解除需求")
            check.toggled.connect(lambda checked, index=slot: self._gear_unlock_changed(index, checked))
            self.gear_checks.append(check)
            grid.addWidget(check, slot, 3)
        body.addLayout(grid)
        self._note(
            body,
            "勾选“解除需求”会清除该装备的八围、资质、内力、门派、专属人物限制。"
            "物品记录共享，其他人物装备同一件也会生效。",
        )

    def toggle_roster(self):
        self.narrow_roster_open = not self.narrow_roster_open
        self.roster_card.setVisible(self.narrow_roster_open or self.width() >= 840)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        narrow = event.size().width() < 840
        self.roster_card.setVisible(self.narrow_roster_open if narrow else True)
        self.roster_toggle.setVisible(narrow and self.model is not None)

    def _show_empty(self, empty):
        self.detail_head.setVisible(not empty)
        self.detail_rule.setVisible(not empty)
        self.scroll.setVisible(not empty)
        self.empty_state.setVisible(empty)
        self.save_as_button.setVisible(not empty)
        self.overwrite_button.setVisible(not empty)
        self.roster_toggle.setVisible((not empty) and self.width() < 840)

    def _enable_editor(self, enabled):
        for widget in (
            self.title_edit, self.effect_filter, self.effect_combo, self.talent_combo,
            self.talent_custom, self.hp, self.maximum, self.save_as_button,
            self.overwrite_button, self.copy_button, self.talent_apply, *self.gear_choose,
        ):
            widget.setEnabled(enabled)
        for check in self.gear_checks:
            check.setEnabled(enabled)

    def _set_file_name(self, text, tip=""):
        metrics = QFontMetrics(ui.font("body", 12))
        self.save_name.setText(metrics.elidedText(text, Qt.TextElideMode.ElideMiddle, 210))
        self.save_name.setToolTip(tip or text)

    def open_save(self):
        start = self.path.parent if self.path else (save.SAVE_DIR if save.SAVE_DIR.is_dir() else save.ROOT)
        filename, _ = QFileDialog.getOpenFileName(self, "打开游戏存档", str(start), "金书存档 (*.zx5);;所有文件 (*)")
        if not filename:
            return
        if not self.confirm_discard():
            return
        self.open_path(Path(filename))

    def open_path(self, path: Path):
        try:
            model = save.GameSave(path.read_bytes())
            root = find_game_root(path)
            if root is None:
                raise save.SaveError("未找到 games.zml5，无法读取称号和天赋资料。")
            tables = GameTables(root, model)
        except (save.SaveError, OSError) as error:
            QMessageBox.critical(self, "无法打开存档", str(error))
            return
        self.model = model
        self.path = path
        self.tables = tables
        self.role_rows = list(model.roles())
        self.role_id = None
        self.original_signature = None
        self.roster_model.set_rows(self.role_rows)
        self.roster_count.setText(f"{len(self.role_rows)} 人" if self.role_rows else "")
        self.roster_hint.setVisible(not self.role_rows)
        self._set_file_name(path.name, str(path))
        self.status.setText(f"已读取 {len(self.role_rows)} 名人物。")
        self.hint.setText(f"存档：{path}")
        self._clear_detail()
        self._enable_editor(False)
        self._show_empty(True)
        if self.role_rows:
            self.table.selectRow(0)

    def _clear_detail(self):
        self.title_edit.clear()
        self.effect_combo.clear()
        self.talent_combo.clear()
        self.effect_desc.clear()
        self.talent_desc.clear()
        self.hp.setValue(0)
        self.maximum.setValue(0)
        self.gear_ids = [save.EMPTY] * 3
        self.gear_unlock = [False] * 3
        for index in range(3):
            self.gear_name_labels[index].setText("—")
            self.gear_checks[index].setChecked(False)
            self.gear_checks[index].setEnabled(False)

    def _roster_selected(self, *_):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        source = self.roster_proxy.mapToSource(rows[0])
        role_id = self.roster_model.role_id(source.row())
        if role_id == self.role_id:
            return
        if not self.confirm_discard():
            self._reselect(role_id)
            return
        self.load_role(role_id)

    def _reselect(self, role_id):
        for row in range(self.roster_proxy.rowCount()):
            source = self.roster_proxy.mapToSource(self.roster_proxy.index(row, 0))
            if self.roster_model.role_id(source.row()) == role_id:
                self.table.selectRow(row)
                break

    def load_role(self, role_id):
        details = self.model.role_details(role_id)
        self.role_id = role_id
        self._show_empty(False)
        self.character.setText(details["name"] or f"人物 #{role_id}")
        self.role_badge.setText(f"#{role_id}")
        self.subtitle.setText(
            f"内功 #{details['inner']} · 轻功 #{details['light']} · 专精 #{details['specialty']}"
        )
        self.title_edit.setText(details["title"])
        self.rebuild_effects(keep=details["title_effect"])
        self.rebuild_talents(keep=details["talent"])
        self.hp.setValue(details["hp"])
        self.maximum.setValue(details["maximum"])
        for slot, item_id in enumerate(details["equipment"]):
            self.gear_ids[slot] = item_id
            already = item_unlocked(self.model, item_id)
            self.gear_unlock[slot] = already
            self.refresh_gear(slot)
            self.gear_checks[slot].blockSignals(True)
            self.gear_checks[slot].setChecked(already)
            self.gear_checks[slot].setEnabled(item_id != save.EMPTY and not already)
            self.gear_checks[slot].setText("无需求" if already else "解除需求")
            self.gear_checks[slot].blockSignals(False)
        self._enable_editor(True)
        self.original_signature = self.current_signature()

    def rebuild_effects(self, *_args, keep=None):
        if self.tables is None:
            return
        if keep is None:
            keep = self.current_effect_id()
        mode = self.effect_filter.currentData() if hasattr(self, "effect_filter") else "all"
        self.effect_combo.blockSignals(True)
        self.effect_combo.clear()
        for effect in self.tables.title_choices(mode or "all"):
            self.effect_combo.addItem(format_effect(effect), effect.id)
            self.effect_combo.setItemData(self.effect_combo.count() - 1, effect.desc, Qt.ItemDataRole.ToolTipRole)
        if keep is not None and self.effect_combo.findData(keep) < 0:
            current = self.tables.title_effect(keep)
            if current is not None:
                text = f"{format_effect(current)}（当前）"
                tip = current.desc
            else:
                text = f"未登记特效 #{keep}" if keep >= 0 else "无特效"
                tip = "游戏资料未登记这个称号特效，仅保留原编号。"
            self.effect_combo.addItem(text, keep)
            self.effect_combo.setItemData(self.effect_combo.count() - 1, tip, Qt.ItemDataRole.ToolTipRole)
        index = self.effect_combo.findData(keep) if keep is not None else -1
        if index >= 0:
            self.effect_combo.setCurrentIndex(index)
        elif self.effect_combo.count():
            self.effect_combo.setCurrentIndex(0)
        self.effect_combo.blockSignals(False)
        self.update_effect_desc()

    def current_effect_id(self):
        if not hasattr(self, "effect_combo"):
            return save.EMPTY
        data = self.effect_combo.currentData()
        return int(data) if data is not None else save.EMPTY

    def update_effect_desc(self, *_):
        effect_id = self.current_effect_id()
        effect = self.tables.title_effect(effect_id) if self.tables else None
        if effect:
            chance = "、".join(f"{value}%" for value in effect.percentages) if effect.percentages else (
                "说明中含概率" if effect.has_chance else "说明中未发现概率"
            )
            self.effect_desc.setText(f"{effect.desc}\n概率：{chance}")
        elif effect_id >= 0:
            self.effect_desc.setText("游戏资料未登记这个称号特效，仅保留原编号。")
        else:
            self.effect_desc.setText("未设置称号特效。")

    def rebuild_talents(self, keep=None):
        if self.tables is None:
            return
        self.talent_combo.blockSignals(True)
        self.talent_combo.clear()
        for talent in self.tables.talent_choices():
            self.talent_combo.addItem(f"#{talent.id} {talent.name}", talent.id)
            tip = talent.desc or "\n".join(talent.effects)
            if tip:
                self.talent_combo.setItemData(self.talent_combo.count() - 1, tip, Qt.ItemDataRole.ToolTipRole)
        if keep is not None and self.talent_combo.findData(keep) < 0:
            name = self.tables.skill_name(keep) if keep >= 0 else "无天赋"
            self.talent_combo.addItem(f"#{keep} {name}", keep)
        index = self.talent_combo.findData(keep) if keep is not None else -1
        self.talent_combo.setCurrentIndex(index if index >= 0 else 0)
        self.talent_combo.blockSignals(False)
        self.update_talent_desc()

    def current_talent_id(self):
        data = self.talent_combo.currentData()
        return int(data) if data is not None else save.EMPTY

    def update_talent_desc(self, *_):
        talent_id = self.current_talent_id()
        talent: Talent | None = self.tables.talent(talent_id) if self.tables else None
        if talent and talent.effects:
            self.talent_desc.setText("效果：" + " · ".join(talent.effects))
        elif talent and talent.desc:
            self.talent_desc.setText(talent.desc)
        elif talent:
            self.talent_desc.setText(f"技能表名称：{talent.name}（游戏资料未登记具体效果）")
        elif talent_id >= 0:
            self.talent_desc.setText(
                f"技能表名称：{self.tables.skill_name(talent_id) if self.tables else '未知'}"
                "（游戏资料未登记具体效果）"
            )
        else:
            self.talent_desc.setText("未设置天赋。")

    def apply_custom_talent(self):
        text = self.talent_custom.text().strip()
        if not text:
            return
        if not text.isdigit():
            QMessageBox.information(self, "编号无效", "请输入 0–32767 之间的技能编号。")
            return
        talent_id = int(text)
        self.rebuild_talents(keep=talent_id)

    def refresh_gear(self, slot):
        item_id = self.gear_ids[slot]
        name = self.model.item_name(item_id)
        requirement = requirement_summary(self.model, item_id)
        if item_id == save.EMPTY:
            text = name
        else:
            text = f"{name}  #{item_id}  ·  {requirement}"
        self.gear_name_labels[slot].setText(text)
        self.gear_name_labels[slot].setToolTip(requirement)
        already = item_unlocked(self.model, item_id)
        check = self.gear_checks[slot]
        check.blockSignals(True)
        check.setChecked(already or self.gear_unlock[slot])
        check.setEnabled(item_id != save.EMPTY and not already)
        check.setText("无需求" if already else "解除需求")
        check.blockSignals(False)
        self.gear_unlock[slot] = already or self.gear_unlock[slot]

    def _gear_unlock_changed(self, slot, checked):
        if self.gear_ids[slot] == save.EMPTY:
            return
        self.gear_unlock[slot] = checked

    def choose_gear(self, slot):
        current_unlock = (
            self.gear_unlock[slot]
            and not item_unlocked(self.model, self.gear_ids[slot])
        )
        dialog = EquipmentDialog(
            self, self.model, slot, self.gear_ids[slot], current_unlock,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        item_id = dialog.choice
        self.gear_ids[slot] = item_id
        already = item_unlocked(self.model, item_id)
        self.gear_unlock[slot] = already or (dialog.choice_unlock and item_id != save.EMPTY)
        self.refresh_gear(slot)

    def copy_title(self):
        if self.model is None:
            return
        dialog = CopyTitleDialog(self, self.model, self.role_rows, self.role_id)
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.source_role is None:
            return
        details = self.model.role_details(dialog.source_role)
        if dialog.mode == "both":
            self.title_edit.setText(details["title"])
        self.rebuild_effects(keep=details["title_effect"])

    def pending_unlocks(self):
        return tuple(
            item for slot, item in enumerate(self.gear_ids)
            if item != save.EMPTY and self.gear_unlock[slot] and not item_unlocked(self.model, item)
        )

    def current_signature(self):
        if self.model is None or self.role_id is None:
            return None
        return (
            self.title_edit.text().strip(),
            self.current_effect_id(),
            self.current_talent_id(),
            self.hp.value(),
            self.maximum.value(),
            tuple(self.gear_ids),
            self.pending_unlocks(),
        )

    def is_dirty(self):
        return self.current_signature() != self.original_signature

    def confirm_discard(self):
        if not self.is_dirty():
            return True
        answer = QMessageBox.question(
            self, "尚未保存", "放弃当前人物尚未保存的修改？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def save(self, overwrite):
        if self.model is None or self.role_id is None:
            return
        if overwrite and not self.is_dirty():
            self.status.setText("没有需要保存的改动。")
            return
        destination = self.path
        if not overwrite:
            name, _ = QFileDialog.getSaveFileName(
                self, "另存为", str(self.path.parent / f"{self.path.stem}-修改.zx5"),
                "金书存档 (*.zx5)",
            )
            if not name:
                return
            destination = Path(name)
            if destination.exists():
                QMessageBox.warning(self, "文件已存在", "请选择一个新文件名。")
                return
        elif not QMessageBox.question(
            self, "覆盖原档",
            f"覆盖 {destination.name}？工具会先备份原档。请先退出游戏。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes:
            return

        unlocks = self.pending_unlocks()
        try:
            data = self.model.with_edits(
                self.role_id, self.hp.value(), self.maximum.value(),
                tuple(self.gear_ids), self.title_edit.text(),
                self.current_effect_id(), self.current_talent_id(), unlocks,
            )
            allowed = self.model.allowed_ranges_for(self.role_id, unlocks)
            checked, backup = save.write_verified(
                destination, self.model, data, allowed, overwrite,
            )
        except (save.SaveError, OSError) as error:
            self.status.setText("保存失败。")
            QMessageBox.critical(self, "保存失败", str(error))
            return

        self.model = checked
        self.path = destination
        self.role_rows = list(checked.roles())
        self.roster_model.set_rows(self.role_rows)
        self.roster_count.setText(f"{len(self.role_rows)} 人")
        self.roster_hint.hide()
        self._set_file_name(destination.name, str(destination))
        self.hint.setText(f"存档：{destination}")
        self.load_role(self.role_id)
        self._reselect(self.role_id)
        suffix = f"。备份 {backup.name}" if backup else "。可将此副本放入游戏的存档槽位"
        self.status.setText(f"已保存并校验 {destination.name}{suffix}。")

    def closeEvent(self, event):
        if self.confirm_discard():
            event.accept()
        else:
            event.ignore()


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    app = QApplication(argv)
    app.setApplicationName("金书红颜录 · 存档校订")
    app.setStyle("Fusion")
    ui.load_fonts(save.ROOT.parent / "resource")
    app.setStyleSheet(ui.stylesheet())
    window = SaveEditor()
    window.show()
    if len(argv) > 1 and Path(argv[1]).is_file():
        window.open_path(Path(argv[1]))
    return app.exec()
