"""Local editor for the Jinshu Hongyan Lu V5.60C save format."""

from datetime import datetime
from hashlib import md5
import lzma
import os
from pathlib import Path
import struct
import sys
import tempfile


ROOT = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
SAVE_DIR = ROOT.parent / "save"
HEADER = b"\x14\0\0\0RunningOnArchiveFile\x01\x01"
PROPERTIES = b"\x5d\x00\x00\x10\x00"
FILTERS = [{"id": lzma.FILTER_LZMA1, "dict_size": 1 << 20, "lc": 3, "lp": 0, "pb": 2}]
ROLE_SIZE = 322
ITEM_SIZE = 190
SCENE_SIZE = 52
SKILL_SIZE = 176
SLOTS = ("武器", "防具", "坐骑")
EMPTY = -1
HP_LIMIT = 9999
TITLE_BYTES = 10

ROLE_TITLE_AT = 0x12
ROLE_HP_AT = 0x22
ROLE_TITLE_EFFECT_AT = 0x2C
ROLE_EQUIP_AT = 0x2E
ROLE_INNER_AT = 0x34
ROLE_LIGHT_AT = 0x36
ROLE_TALENT_AT = 0x40
ROLE_SPECIALTY_AT = 0x44
ROLE_ARTS_AT = 0x7E
ART_SLOTS = 30
ART_EMPTY = 0

ITEM_EXCLUSIVE_AT = 0x72
ITEM_ENERGY_KIND_AT = 0x74
ITEM_REQ_OFFSETS = tuple(range(0x78, 0x90, 2))
ITEM_REQ_SECT_AT = 0xB6


class SaveError(ValueError):
    pass


def rotate_words(data, encode=False):
    end = len(data) & ~1
    result = bytearray(data)
    for index, (word,) in enumerate(struct.iter_unpack("<H", data[:end])):
        if encode:
            word ^= 0x1ae3
            word = ((word << 7) | (word >> 9)) & 0xffff
        else:
            word = (((word >> 7) | (word << 9)) & 0xffff) ^ 0x1ae3
        struct.pack_into("<H", result, index * 2, word)
    return bytes(result)


def read_archive(blob):
    position = len(HEADER)
    if not blob.startswith(HEADER) or len(blob) < position + 13:
        raise SaveError("无法识别这个 .zx5 文件。")
    raw_size, packed_size = struct.unpack_from("<II", blob, position)
    payload = blob[position + 8:]
    if not 0 < raw_size <= 64 * 1024 * 1024 or packed_size != len(payload):
        raise SaveError("存档头部的长度与文件不符。")
    payload = rotate_words(payload)
    if not payload.startswith(PROPERTIES):
        raise SaveError("这个存档使用了不同的压缩参数。")
    decoder = lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=FILTERS)
    # Native saves may omit the LZMA end marker. The archive header defines
    # the output boundary, and the member lengths and character MD5 follow.
    raw = decoder.decompress(payload[5:], max_length=raw_size)
    if len(raw) != raw_size:
        raise SaveError("存档解压后的长度与头部不符。")
    return raw


def write_archive(raw):
    compressed = lzma.compress(raw, format=lzma.FORMAT_RAW, filters=FILTERS)
    payload = rotate_words(PROPERTIES + compressed, encode=True)
    return HEADER + struct.pack("<II", len(raw), len(payload)) + payload


def u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def read_members(raw, required_member=b"save/R.grp"):
    count = u32(raw, 0)
    if not 1 <= count <= 64:
        raise SaveError("存档目录的文件数量异常。")
    names = []
    cursor = 4
    for _ in range(count):
        length = u32(raw, cursor)
        cursor += 4
        if not 1 <= length <= 1024 or cursor + length > len(raw):
            raise SaveError("存档目录的文件名长度异常。")
        names.append(raw[cursor:cursor + length])
        cursor += length
    if len(set(names)) != count or u32(raw, cursor) != count:
        raise SaveError("存档目录格式异常。")
    sizes = struct.unpack_from(f"<{count}I", raw, cursor + 4)
    cursor += 4 + count * 4
    if u32(raw, cursor) != count:
        raise SaveError("存档目录与数据数量不符。")
    cursor += 4
    result = {}
    for name, size in zip(names, sizes):
        if u32(raw, cursor) != size:
            raise SaveError("存档内部文件长度不符。")
        start = cursor + 4
        cursor = start + size
        result[name] = (start, cursor)
    if cursor != len(raw):
        raise SaveError("档案目录长度不符。")
    if required_member is not None and required_member not in result:
        raise SaveError("未找到完整的人物数据。")
    return result


def field_text(data):
    return data.split(b"\0", 1)[0].decode("gbk", errors="replace").strip()


def encode_title(text):
    """Encode a displayed title into the fixed 10-byte GBK field."""
    text = text.strip()
    try:
        encoded = text.encode("gbk")
    except UnicodeEncodeError as error:
        raise SaveError("称号里含有 GBK 无法保存的字符。") from error
    if b"\0" in encoded:
        raise SaveError("称号不能包含空字符。")
    if len(encoded) > TITLE_BYTES:
        raise SaveError(f"称号最多 {TITLE_BYTES // 2} 个汉字（{TITLE_BYTES} 字节）。")
    return encoded.ljust(TITLE_BYTES, b"\0")


class GameSave:
    def __init__(self, blob):
        self.blob = blob
        try:
            self._parse()
        except (struct.error, lzma.LZMAError) as error:
            raise SaveError("存档损坏，或格式与 V5.60C 不兼容。") from error

    def _parse(self):
        self.archive = read_archive(self.blob)
        self.start, self.end = read_members(self.archive)[b"save/R.grp"]
        encoded = rotate_words(self.archive[self.start:self.end])
        self.signature = len(encoded) - 0x56c
        if self.signature < 68:
            raise SaveError("人物数据长度异常。")
        self.table_at = self.signature + 0x2c
        self.table = encoded[self.table_at:self.table_at + 256]
        if len(set(self.table)) != 256:
            raise SaveError("人物数据的替换表无效。")
        inverse = bytearray(256)
        for index, value in enumerate(self.table):
            inverse[value] = index
        plain = bytearray(encoded.translate(inverse))
        plain[self.table_at:self.table_at + 256] = self.table
        signature_end = self.signature + 32
        digest = plain[self.signature:signature_end]
        plain[self.signature:signature_end] = b"\x1f" * 32
        if md5(plain).hexdigest().encode("ascii") != digest:
            raise SaveError("人物数据的 MD5 校验不匹配。")
        plain[self.signature:signature_end] = digest
        if plain[0x2e:0x33] != b"V5.60":
            raise SaveError("当前修改器只支持 V5.60 格式的玩家存档。")
        self.plain = bytes(plain)

        # Two metadata vectors precede the role table.
        cursor = 0x3c
        for _ in range(2):
            count = u32(plain, cursor)
            cursor += 4 + 4 * count
            if cursor + 4 > self.signature:
                raise SaveError("人物表前的存档索引越界。")
        self.role_count = u32(plain, cursor)
        self.roles_at = cursor + 4
        items_count_at = self.roles_at + self.role_count * ROLE_SIZE
        if not 1 <= self.role_count <= 32767 or items_count_at + 4 > self.signature:
            raise SaveError("人物表长度异常。")
        self.item_count = u32(plain, items_count_at)
        self.items_at = items_count_at + 4
        if not 1 <= self.item_count <= 32767 or self.items_at + self.item_count * ITEM_SIZE > self.signature:
            raise SaveError("物品表长度异常。")
        if field_text(self._item(0)[:20]) != "空物品":
            raise SaveError("无法确认物品表位置。")

    def _item(self, item_id):
        start = self.items_at + item_id * ITEM_SIZE
        return self.plain[start:start + ITEM_SIZE]

    def roles(self):
        for role_id in range(self.role_count):
            start = self.roles_at + role_id * ROLE_SIZE
            name = field_text(self.plain[start + 8:start + 18])
            title = field_text(self.plain[start + 18:start + 28])
            if name:
                yield role_id, name, title

    def values(self, role_id):
        if not 0 <= role_id < self.role_count:
            raise SaveError("人物编号越界。")
        start = self.roles_at + role_id * ROLE_SIZE
        hp, maximum = struct.unpack_from("<HH", self.plain, start + ROLE_HP_AT)
        equipment = struct.unpack_from("<hhh", self.plain, start + ROLE_EQUIP_AT)
        return hp, maximum, equipment

    def role_details(self, role_id):
        if not 0 <= role_id < self.role_count:
            raise SaveError("人物编号越界。")
        start = self.roles_at + role_id * ROLE_SIZE
        hp, maximum, equipment = self.values(role_id)
        return {
            "name": field_text(self.plain[start + 8:start + 18]),
            "title": field_text(self.plain[start + ROLE_TITLE_AT:start + ROLE_TITLE_AT + TITLE_BYTES]),
            "hp": hp,
            "maximum": maximum,
            "equipment": equipment,
            "title_effect": struct.unpack_from("<h", self.plain, start + ROLE_TITLE_EFFECT_AT)[0],
            "talent": struct.unpack_from("<h", self.plain, start + ROLE_TALENT_AT)[0],
            "inner": struct.unpack_from("<h", self.plain, start + ROLE_INNER_AT)[0],
            "light": struct.unpack_from("<h", self.plain, start + ROLE_LIGHT_AT)[0],
            "specialty": struct.unpack_from("<h", self.plain, start + ROLE_SPECIALTY_AT)[0],
            "arts": struct.unpack_from(f"<{ART_SLOTS}h", self.plain, start + ROLE_ARTS_AT),
        }

    def skill_count(self):
        scenes_at = self.items_at + self.item_count * ITEM_SIZE
        if scenes_at + 4 > self.signature:
            return 0
        scene_count = u32(self.plain, scenes_at)
        count_at = scenes_at + 4 + scene_count * SCENE_SIZE
        if not 1 <= scene_count <= 32767 or count_at + 4 > self.signature:
            return 0
        count = u32(self.plain, count_at)
        start = count_at + 4
        if not 1 <= count <= 32767 or start + count * SKILL_SIZE > self.signature:
            return 0
        return count

    def item_name(self, item_id):
        if item_id == EMPTY:
            return "未装备"
        if 0 <= item_id < self.item_count:
            return field_text(self._item(item_id)[:20]) or f"物品 #{item_id}"
        return f"未知物品 #{item_id}"

    def item_is_equipment(self, item_id):
        if not 0 < item_id < self.item_count:
            return False
        item = self._item(item_id)
        kind, category = struct.unpack_from("<hh", item, 0x38)
        return category == 1 and kind in (0, 1, 2) and struct.unpack_from("<h", item, 0x76)[0] == 2

    def is_equipment(self, item_id, slot):
        if not self.item_is_equipment(item_id):
            return False
        kind = struct.unpack_from("<h", self._item(item_id), 0x38)[0]
        return kind == slot

    def equipment(self, slot):
        return [(EMPTY, "未装备")] + [
            (item, self.item_name(item))
            for item in range(1, self.item_count) if self.is_equipment(item, slot)
        ]

    def item_requirements(self, item_id):
        if not 0 < item_id < self.item_count:
            raise SaveError("物品编号越界。")
        at = self.items_at + item_id * ITEM_SIZE
        values = {
            "exclusive": struct.unpack_from("<h", self.plain, at + ITEM_EXCLUSIVE_AT)[0],
            "energy_kind": struct.unpack_from("<h", self.plain, at + ITEM_ENERGY_KIND_AT)[0],
            "sect": struct.unpack_from("<h", self.plain, at + ITEM_REQ_SECT_AT)[0],
        }
        for offset in ITEM_REQ_OFFSETS:
            values[offset] = struct.unpack_from("<h", self.plain, at + offset)[0]
        return values

    def allowed_ranges_for(self, role_id, unlocked_items):
        """Byte ranges that a save edit is permitted to touch."""
        start = self.roles_at + role_id * ROLE_SIZE
        ranges = [
            (start + ROLE_TITLE_AT, start + ROLE_TITLE_AT + TITLE_BYTES),
            (start + ROLE_HP_AT, start + ROLE_HP_AT + 4),
            (start + ROLE_TITLE_EFFECT_AT, start + ROLE_EQUIP_AT),
            (start + ROLE_EQUIP_AT, start + ROLE_EQUIP_AT + 6),
            (start + ROLE_TALENT_AT, start + ROLE_TALENT_AT + 2),
            (start + ROLE_SPECIALTY_AT, start + ROLE_SPECIALTY_AT + 2),
            (start + ROLE_ARTS_AT, start + ROLE_ARTS_AT + ART_SLOTS * 2),
            (self.signature, self.signature + 32),
        ]
        for item_id in unlocked_items:
            at = self.items_at + item_id * ITEM_SIZE
            ranges.extend([
                (at + ITEM_EXCLUSIVE_AT, at + ITEM_ENERGY_KIND_AT + 2),
                (at + 0x78, at + 0x90),
                (at + ITEM_REQ_SECT_AT, at + ITEM_REQ_SECT_AT + 2),
            ])
        return ranges

    def with_edits(self, role_id, hp, maximum, equipment, title_text, title_effect,
                   talent, unlocked_items=(), specialty=None, arts=None):
        details = self.role_details(role_id)
        old_hp, old_maximum = details["hp"], details["maximum"]
        old_equipment = details["equipment"]
        specialty = details["specialty"] if specialty is None else int(specialty)
        arts = details["arts"] if arts is None else tuple(int(value) for value in arts)

        if (hp, maximum) != (old_hp, old_maximum) and not 0 <= hp <= maximum <= HP_LIMIT:
            raise SaveError("当前生命和生命上限须在 0 到 9999 之间，且当前生命不能高于上限。")
        if len(equipment) != len(SLOTS):
            raise SaveError("装备槽数量不符。")
        for slot, (old, new) in enumerate(zip(old_equipment, equipment)):
            if new not in (old, EMPTY) and not self.is_equipment(new, slot):
                raise SaveError(f"所选物品无法放入{SLOTS[slot]}槽。")

        title_field = encode_title(title_text)
        title_effect = int(title_effect)
        talent = int(talent)
        for label, value in (("称号特效", title_effect), ("天赋", talent)):
            if not EMPTY <= value <= 32767:
                raise SaveError(f"{label}编号超出范围。")
        if not 0 <= specialty <= 32767:
            raise SaveError("专精武学编号超出范围。")
        if len(arts) != ART_SLOTS:
            raise SaveError(f"武学栏位必须是 {ART_SLOTS} 格。")
        count = self.skill_count()
        if count:
            if talent not in (EMPTY, details["talent"]) and not 0 <= talent < count:
                raise SaveError("天赋编号超出技能表范围。")
            if specialty and specialty >= count:
                raise SaveError("专精武学编号超出技能表范围。")
            for value in arts:
                if not ART_EMPTY <= value < count:
                    raise SaveError(f"武学编号 {value} 超出技能表范围。")

        unlocked = tuple(sorted({int(item) for item in unlocked_items}))
        for item_id in unlocked:
            if not self.item_is_equipment(item_id):
                raise SaveError(f"物品 #{item_id} 不是可解除限制的装备。")

        equipment = tuple(equipment)
        start = self.roles_at + role_id * ROLE_SIZE
        old_title_field = bytes(self.plain[start + ROLE_TITLE_AT:start + ROLE_TITLE_AT + TITLE_BYTES])
        if (hp, maximum, equipment, title_field, title_effect, talent, specialty, arts, unlocked) == (
                old_hp, old_maximum, old_equipment,
                old_title_field, details["title_effect"], details["talent"],
                details["specialty"], details["arts"], ()):
            return self.blob

        plain = bytearray(self.plain)
        plain[start + ROLE_TITLE_AT:start + ROLE_TITLE_AT + TITLE_BYTES] = title_field
        struct.pack_into("<HH", plain, start + ROLE_HP_AT, hp, maximum)
        struct.pack_into("<h", plain, start + ROLE_TITLE_EFFECT_AT, title_effect)
        struct.pack_into("<hhh", plain, start + ROLE_EQUIP_AT, *equipment)
        struct.pack_into("<h", plain, start + ROLE_TALENT_AT, talent)
        struct.pack_into("<h", plain, start + ROLE_SPECIALTY_AT, specialty)
        struct.pack_into(f"<{ART_SLOTS}h", plain, start + ROLE_ARTS_AT, *arts)

        for item_id in unlocked:
            at = self.items_at + item_id * ITEM_SIZE
            struct.pack_into("<h", plain, at + ITEM_EXCLUSIVE_AT, EMPTY)
            struct.pack_into("<h", plain, at + ITEM_ENERGY_KIND_AT, EMPTY)
            for offset in ITEM_REQ_OFFSETS:
                struct.pack_into("<h", plain, at + offset, 0)
            struct.pack_into("<h", plain, at + ITEM_REQ_SECT_AT, EMPTY)

        return self._finish(plain)

    def _finish(self, plain):
        signature_end = self.signature + 32
        plain[self.signature:signature_end] = b"\x1f" * 32
        plain[self.signature:signature_end] = md5(plain).hexdigest().encode("ascii")
        encoded = bytearray(plain.translate(self.table))
        encoded[self.table_at:self.table_at + 256] = self.table
        raw = (self.archive[:self.start] + rotate_words(encoded, encode=True)
               + self.archive[self.end:])
        return write_archive(raw)

    def with_unlocked_items(self, unlocked_items):
        """Clear requirement fields of the given equipment records only."""
        unlocked = tuple(sorted({int(item) for item in unlocked_items}))
        for item_id in unlocked:
            if not self.item_is_equipment(item_id):
                raise SaveError(f"物品 #{item_id} 不是可解除限制的装备。")
        if not unlocked:
            return self.blob
        plain = bytearray(self.plain)
        for item_id in unlocked:
            at = self.items_at + item_id * ITEM_SIZE
            struct.pack_into("<h", plain, at + ITEM_EXCLUSIVE_AT, EMPTY)
            struct.pack_into("<h", plain, at + ITEM_ENERGY_KIND_AT, EMPTY)
            for offset in ITEM_REQ_OFFSETS:
                struct.pack_into("<h", plain, at + offset, 0)
            struct.pack_into("<h", plain, at + ITEM_REQ_SECT_AT, EMPTY)
        return self._finish(plain)

    def with_values(self, role_id, hp, maximum, equipment):
        details = self.role_details(role_id)
        return self.with_edits(role_id, hp, maximum, equipment, details["title"],
                               details["title_effect"], details["talent"],
                               specialty=details["specialty"], arts=details["arts"])


def write_verified(destination, model, new_data, allowed_ranges, overwrite):
    checked = GameSave(new_data)
    if (checked.role_count != model.role_count or checked.item_count != model.item_count
            or checked.signature != model.signature):
        raise SaveError("生成的存档结构发生了变化。")
    if (checked.archive[:checked.start] != model.archive[:model.start]
            or checked.archive[checked.end:] != model.archive[model.end:]):
        raise SaveError("生成的存档改变了人物数据以外的内容。")

    allowed = bytearray(len(model.plain))
    for low, high in allowed_ranges:
        allowed[low:high] = b"\x01" * (high - low)
    for index, (before, after) in enumerate(zip(model.plain, checked.plain)):
        if before != after and not allowed[index]:
            raise SaveError(f"生成的存档改变了未选定的字段（偏移 {index:#x}）。")

    backup = None
    if overwrite:
        if destination.read_bytes() != model.blob:
            raise SaveError("原档已在游戏或其他程序中变动。请重新打开后再编辑。")
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        backup = destination.with_name(f"{destination.name}.bak-{stamp}")
        with backup.open("xb") as file:
            file.write(model.blob)
    staged = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as file:
            staged = Path(file.name)
            file.write(new_data)
            file.flush()
            os.fsync(file.fileno())
        if overwrite:
            if destination.read_bytes() != model.blob:
                raise SaveError("原档在保存过程中发生变动。请重新打开。")
            os.replace(staged, destination)
        else:
            # On Windows rename fails if another file already occupies the destination.
            os.rename(staged, destination)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)
    return checked, backup


if __name__ == "__main__":
    from editor_ui import main

    raise SystemExit(main())
