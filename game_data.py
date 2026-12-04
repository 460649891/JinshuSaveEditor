"""Game data tables used by the save editor (titles, talents and skill names)."""

from __future__ import annotations

import csv
import io
import lzma
import re
import struct
from dataclasses import dataclass
from pathlib import Path

from JinshuSaveEditor import (
    FILTERS,
    ITEM_SIZE,
    PROPERTIES,
    ROOT,
    SCENE_SIZE,
    SKILL_SIZE,
    GameSave,
    SaveError,
    field_text,
    read_archive,
    read_members,
    rotate_words,
    u32,
)


ZML5_HEADER = b"RunningOnArchiveFile\0"
SUIT_RECORD = struct.Struct("<14h20s")
SUIT_STATS = ("攻击", "防御", "轻功", "拳掌", "御剑", "兵器", "指腿", "暗毒")
TALK_KEY = bytes(range(255, -1, -1))


@dataclass(frozen=True)
class TitleEffect:
    id: int
    name: str
    desc: str
    has_chance: bool
    percentages: tuple[int, ...]


@dataclass(frozen=True)
class Talent:
    id: int
    name: str
    desc: str
    documented: bool
    effects: tuple[str, ...] = ()
    detail: str = ""


@dataclass(frozen=True)
class Suit:
    name: str
    equipment: tuple[int, int, int]
    inner: int
    light: int
    bonuses: tuple[int, ...]
    talent: int


def _number(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _signed(value, suffix="%"):
    return f"{value:+.0f}{suffix}" if abs(value - round(value)) < 0.05 else f"{value:+g}{suffix}"


def talent_effects(row: list[str]) -> tuple[str, ...]:
    """Turn the structured talent columns of games.zml5 into readable lines."""
    def cell(index):
        return row[index].strip() if index < len(row) else ""

    def number(index):
        return _number(cell(index))

    effects: list[str] = []
    for index, name in ((6, "裸攻"), (7, "裸防"), (8, "裸轻")):
        value = number(index)
        if value:
            effects.append(f"{name} {_signed(value, '')}")
    for index, name in ((9, "攻击"), (10, "防御"), (11, "轻功")):
        value = number(index)
        if value:
            effects.append(f"{name} ×{value / 100:.2f}")
    for index, name in ((13, "对敌攻击"), (14, "对敌防御"), (15, "对敌轻功"), (16, "对敌次序")):
        value = number(index)
        if value:
            effects.append(f"{name} ×{value / 100:.2f}")
    value = number(12)
    if value:
        effects.append(f"行动次序 ×{value / 100:.2f}")
    for index, name in ((17, "双击"), (18, "暴击")):
        value = number(index)
        if value:
            effects.append(f"{name} {_signed(value)}")
    for index, name in ((19, "移动格数"), (20, "攻击移动"), (21, "杀伤范围")):
        value = number(index)
        if value:
            effects.append(f"{name} {_signed(value, '')}")

    def percent(index, name):
        value = number(index)
        if value:
            effects.append(f"{name} {_signed(value - 100)}")

    def series(pair, name, delta=True):
        label = cell(pair)
        value = number(pair + 1)
        if label and value is not None:
            amount = value - 100 if delta else value
            effects.append(f"{label} {name} {_signed(amount)}")

    percent(22, "命中")
    series(23, "命中")
    percent(25, "防御时敌命中")
    series(26, "防御时敌命中")
    percent(28, "威力")
    series(29, "威力")
    percent(31, "防御时敌威力")
    series(32, "防御时敌威力")
    percent(34, "伤害")
    series(35, "伤害")
    percent(37, "受击伤害")
    series(38, "受击伤害")
    value = number(40)
    if value:
        effects.append(f"大招触发 {_signed(value)}")
    series(41, "大招触发", delta=False)
    for index, name in ((43, "内伤"), (44, "内伤减免"), (45, "攻击吸血")):
        value = number(index)
        if value:
            effects.append(f"{name} {_signed(value)}")

    immune = cell(46)
    if immune:
        effects.append("免疫 " + "、".join(immune.split()))
    abnormal = cell(47)
    if abnormal:
        detail = []
        chance = cell(48)
        turns = cell(49)
        if chance:
            detail.append(f"{chance}%")
        if turns:
            detail.append(f"{turns} 回合")
        suffix = f"（{'，'.join(detail)}）" if detail else ""
        effects.append(f"造成异常 {abnormal}{suffix}")
    for index, name in ((50, "反弹伤害"), (51, "转移伤害"), (52, "反震伤害")):
        value = number(index)
        if value:
            effects.append(f"{name} {_signed(value)}")
    turns = number(3)
    if turns:
        effects.append(f"持续 {turns:g} 回合")
    if cell(4):
        effects.append("对己方有利")
    if cell(5):
        effects.append("对敌方有害")
    note = cell(53)
    if note:
        effects.append(note)
    return tuple(effects)


def read_zml5_text(path: Path) -> str:
    blob = path.read_bytes()
    if len(blob) < 27 or not blob.startswith(ZML5_HEADER):
        raise SaveError(f"无法识别 {path.name} 的文件头。")
    size, = struct.unpack_from("<I", blob, 23)
    flags = blob[21:23]
    payload = blob[27:]
    if flags == b"\x01\x01":
        payload = rotate_words(payload)
        if not payload.startswith(PROPERTIES):
            raise SaveError(f"{path.name} 的压缩参数不符。")
        decoder = lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=FILTERS)
        payload = decoder.decompress(payload[5:], max_length=size)
    elif flags != b"\x00\x00":
        raise SaveError(f"{path.name} 使用了未知的存储方式。")
    if len(payload) < size:
        raise SaveError(f"{path.name} 的数据长度不足。")
    return payload[:size].decode("gbk", errors="replace")


def parse_percentages(desc: str) -> tuple[int, ...]:
    return tuple(int(value) for value in re.findall(r"(\d+)\s*%", desc))


def has_chance(desc: str) -> bool:
    return any(token in desc for token in ("%", "几率", "概率", "机率"))


def skill_table(model: GameSave):
    """Return (count, start_offset) of the skill records."""
    scenes_at = model.items_at + model.item_count * ITEM_SIZE
    if scenes_at + 4 > model.signature:
        return 0, 0
    scene_count = u32(model.plain, scenes_at)
    count_at = scenes_at + 4 + scene_count * SCENE_SIZE
    if not 1 <= scene_count <= 32767 or count_at + 4 > model.signature:
        return 0, 0
    count = u32(model.plain, count_at)
    start = count_at + 4
    if not 1 <= count <= 32767 or start + count * SKILL_SIZE > model.signature:
        return 0, 0
    return count, start


def skill_names(model: GameSave) -> dict[int, str]:
    count, start = skill_table(model)
    names = {}
    for skill_id in range(count):
        at = start + skill_id * SKILL_SIZE
        name = field_text(model.plain[at:at + 10])
        if name:
            names[skill_id] = name
    return names


class GameTables:
    def __init__(self, game_root: Path, model: GameSave | None = None):
        self.game_root = Path(game_root)
        self.title_effects: dict[int, TitleEffect] = {}
        self.talents: dict[int, Talent] = {}
        self.skills: dict[int, str] = {}
        self.suits: dict[tuple[int, int, int], Suit] = {}
        self.model = model
        self.talk = b""
        self.talk_ends: tuple[int, ...] = ()
        self.skill_count, self.skill_start = skill_table(model) if model is not None else (0, 0)
        self._load(model)

    def _load_suits(self):
        path = self.game_root / "resource" / "lists.z5"
        if not path.is_file():
            path = self.game_root / "lists.z5"
        if not path.is_file():
            return
        try:
            raw = read_archive(path.read_bytes())
            members = read_members(raw, required_member=None)
            if b"list/suit.bin" not in members:
                return
            start, end = members[b"list/suit.bin"]
            for *fields, name_bytes in SUIT_RECORD.iter_unpack(raw[start:end]):
                name = field_text(name_bytes)
                if not name:
                    continue
                # The game compares the weapon, armor and mount in order and uses the first match.
                self.suits.setdefault(
                    tuple(fields[:3]),
                    Suit(name, tuple(fields[:3]), fields[3], fields[4],
                         tuple(fields[5:13]), fields[13]),
                )
        except (OSError, SaveError, lzma.LZMAError, struct.error):
            self.suits = {}

    def _load_dialogue(self):
        path = self.game_root / "resource" / "td.zx5"
        if not path.is_file():
            path = self.game_root / "td.zx5"
        if not path.is_file():
            return
        try:
            raw = read_archive(path.read_bytes())
            members = read_members(raw, required_member=None)
            if b"resource/talk.grp" not in members or b"resource/talk.idx" not in members:
                return
            start, end = members[b"resource/talk.grp"]
            talk = raw[start:end]
            start, end = members[b"resource/talk.idx"]
            ends = tuple(value for value, in struct.iter_unpack("<I", raw[start:end]))
            if not ends or ends[-1] != len(talk):
                return
            if any(a > b for a, b in zip(ends, ends[1:])):
                return
            self.talk, self.talk_ends = talk, ends
        except (OSError, SaveError, lzma.LZMAError, struct.error):
            self.talk, self.talk_ends = b"", ()

    def _dialogue(self, number: int) -> str:
        if not 0 < number < len(self.talk_ends):
            return ""
        start, end = self.talk_ends[number - 1:number + 1]
        return (self.talk[start:end].rstrip(b"\0").translate(TALK_KEY)
                .decode("gbk", errors="replace").strip())

    def _skill_effect(self, skill_id: int) -> str:
        """Passive dialogue text stored at skill+0x16, used by talents and inner arts."""
        if self.model is None or not 0 <= skill_id < self.skill_count:
            return ""
        at = self.skill_start + skill_id * SKILL_SIZE
        passive, _active = struct.unpack_from("<HH", self.model.plain, at + 0x16)
        return self._dialogue(passive)

    def skill_effect_text(self, skill_id: int, show_use: bool = True) -> str:
        """内功/轻功的说明文本：技能记录 +0x16 的被动与主动对话编号。"""
        if self.model is None or not 0 <= skill_id < self.skill_count:
            return ""
        at = self.skill_start + skill_id * SKILL_SIZE
        passive, active = struct.unpack_from("<HH", self.model.plain, at + 0x16)
        passive_text = self._dialogue(passive)
        active_text = self._dialogue(active) if show_use else ""
        if active_text and active_text != passive_text:
            parts = []
            if passive_text:
                parts.append(f"装备效果\n{passive_text}")
            parts.append(f"使用效果\n{active_text}")
            return "\n\n".join(parts)
        return passive_text

    def skill_power(self, skill_id: int) -> int:
        """技能记录 +0x5E 的 10 级基础威力；无效编号返回 0。"""
        if self.model is None or not 0 <= skill_id < self.skill_count:
            return 0
        at = self.skill_start + skill_id * SKILL_SIZE + 0x5E
        power, = struct.unpack_from("<h", self.model.plain, at)
        return max(0, power)

    def _games_path(self) -> Path:
        plain = self.game_root / "resource" / "games.zml5"
        if plain.is_file():
            return plain
        packed = self.game_root / "games.zml5"
        if packed.is_file():
            return packed
        raise SaveError("未找到 games.zml5，无法读取称号和天赋资料。")

    def _load(self, model: GameSave | None):
        text = read_zml5_text(self._games_path())
        rows = list(csv.reader(io.StringIO(text)))
        documented_talents: dict[int, Talent] = {}
        for row in rows:
            if len(row) < 4 or not row[1].strip().isdigit():
                continue
            kind = row[2].strip()
            item_id = int(row[1])
            name = row[0].strip() or f"#{item_id}"
            desc = row[3].strip()
            if kind == "称号特效":
                self.title_effects[item_id] = TitleEffect(
                    item_id, name, desc, has_chance(desc), parse_percentages(desc)
                )
            elif kind == "天赋":
                documented_talents[item_id] = Talent(
                    item_id, name, desc, True, talent_effects(row)
                )

        if model is not None:
            self.skills = skill_names(model)
            for role_id, _name, _title in model.roles():
                talent = model.role_details(role_id)["talent"]
                if talent > 0:
                    documented_talents.setdefault(
                        talent, Talent(talent, self.skills.get(talent, f"技能 #{talent}"), "", False)
                    )

        self._load_dialogue()
        for talent_id, talent in documented_talents.items():
            skill_name = self.skills.get(talent_id)
            if skill_name:
                talent = Talent(talent.id, skill_name, talent.desc, talent.documented, talent.effects)
            self.talents[talent_id] = Talent(
                talent.id, talent.name, talent.desc, talent.documented,
                talent.effects, self._skill_effect(talent_id),
            )

        self._load_suits()

    def title_effect(self, effect_id: int) -> TitleEffect | None:
        return self.title_effects.get(effect_id)

    def talent(self, talent_id: int) -> Talent | None:
        return self.talents.get(talent_id)

    def title_choices(self, mode: str = "all") -> list[TitleEffect]:
        items = sorted(self.title_effects.values(), key=lambda item: item.id)
        if mode == "plain":
            return [item for item in items if not item.has_chance]
        if mode == "chance":
            return [item for item in items if item.has_chance]
        return items

    def talent_choices(self) -> list[Talent]:
        return sorted(self.talents.values(), key=lambda item: (item.name, item.id))

    def skill_name(self, skill_id: int) -> str:
        return self.skills.get(skill_id, f"技能 #{skill_id}" if skill_id >= 0 else "无")

    def suit_for(self, equipment) -> Suit | None:
        return self.suits.get(tuple(equipment))


def find_game_root(save_path: Path | None = None) -> Path | None:
    candidates = []
    if save_path is not None:
        candidates.append(Path(save_path).resolve().parent.parent)
    candidates.append(ROOT.parent)
    for candidate in candidates:
        if (candidate / "resource" / "games.zml5").is_file() or (candidate / "games.zml5").is_file():
            return candidate
    return None
