"""游戏程序文件补丁：版本校验、移动备份、二次确认与回滚。

补丁点必须先在游戏程序上完成动态定位与验证，才能登记到 TARGETS。
未登记补丁点时状态为 locked，任何文件都不会被修改。
"""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import struct
import subprocess
import time

from title_sites import (
    GAME_FILE,
    GAME_SHA256,
    SITE_LABELS,
    TITLE_GATES,
    TITLE_NOTES,
    TITLE_SITES,
)

BACKUP_DIR_NAME = "_jinshu_backup"
PROCESS_NAME = "jshyl5_game.exe"
TOKEN_TTL = 300
MAX_PATCHES = 64

# 登记格式（确认补丁点后填入，当前为空表示功能锁定）：
# {
#     "id": "nick-chance",
#     "label": "称号特效概率",
#     "file": "jshyl5_win32.dll",
#     "sha256": "<原始文件 SHA-256>",
#     "patches": [
#         {
#             "offset": 0x1234,
#             "expect": "74 05",
#             "replace": "EB 05",
#             "label": "通微显化：几率判定改为必定触发",
#         },
#     ],
# }
TARGETS: list[dict] = []

_TOKENS: dict[str, dict] = {}


class PatchError(RuntimeError):
    """补丁流程中的可预期错误。"""


def _sha256(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def _stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S-%f")


def _hex_bytes(text: str) -> bytes:
    try:
        return bytes.fromhex(text.replace(" ", ""))
    except (TypeError, ValueError) as exc:
        raise PatchError(f"补丁字节格式无效：{text!r}") from exc


def _entry(target_id: str, manifest: list[dict] | None = None) -> dict:
    for item in manifest if manifest is not None else TARGETS:
        if item.get("id") == target_id:
            return item
    raise PatchError("未找到对应的补丁项目。")


def _target_file(root: Path, entry: dict) -> Path:
    name = str(entry.get("file", ""))
    if not name or Path(name).name != name:
        raise PatchError("补丁目标文件名无效。")
    return Path(root) / name


def _patches(entry: dict) -> list[dict]:
    raw = entry.get("patches") or []
    if len(raw) > MAX_PATCHES:
        raise PatchError("补丁点数量超出上限。")
    result = []
    for patch in raw:
        offset = patch.get("offset")
        if not isinstance(offset, int) or offset < 0:
            raise PatchError("补丁偏移无效。")
        expect = _hex_bytes(patch.get("expect", ""))
        replace = _hex_bytes(patch.get("replace", ""))
        if not expect or len(expect) != len(replace):
            raise PatchError("补丁替换字节长度不一致。")
        result.append({
            "offset": offset,
            "expect": expect,
            "replace": replace,
            "label": str(patch.get("label", "")),
        })
    return result


def game_running(name: str = PROCESS_NAME) -> bool:
    try:
        completed = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {name}", "/NH"],
            capture_output=True,
            timeout=6,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return False
    raw = completed.stdout or b""
    for encoding in ("mbcs", "oem", "utf-8"):
        try:
            text = raw.decode(encoding)
            break
        except (UnicodeDecodeError, LookupError):
            continue
    else:
        text = raw.decode("latin1", "ignore")
    return name.lower() in text.lower()


def _backup_root(root: Path) -> Path:
    return Path(root) / BACKUP_DIR_NAME


def _read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _records(root: Path, target_id: str) -> list[dict]:
    directory = _backup_root(root)
    if not directory.is_dir():
        return []
    items = []
    for folder in directory.iterdir():
        if not folder.is_dir():
            continue
        record = _read_json(folder / "record.json")
        if not record or record.get("target") != target_id:
            continue
        backup = folder / str(record.get("backup", ""))
        record["_dir"] = folder
        record["_backup"] = backup
        record["_valid"] = backup.is_file() and _sha256(backup.read_bytes()) == record.get("original_sha256")
        items.append(record)
    items.sort(key=lambda item: (item.get("created", ""), item["_dir"].name), reverse=True)
    return items


def _inspect(root: Path, entry: dict) -> dict:
    patches = _patches(entry)
    path = _target_file(root, entry)
    item = {
        "id": entry.get("id"),
        "label": str(entry.get("label") or entry.get("id")),
        "file": str(entry.get("file")),
        "path": str(path),
        "patches": len(patches),
        "backupAvailable": bool(_records(root, entry.get("id"))),
        "state": "locked",
        "reason": "",
        "patchLabels": [patch["label"] for patch in patches if patch["label"]],
    }
    if not patches:
        item["reason"] = "补丁点尚未确认，功能保持锁定。"
        return item
    if not path.is_file():
        item["state"] = "missing"
        item["reason"] = "未找到目标文件。"
        return item
    blob = path.read_bytes()
    digest = _sha256(blob)
    original = str(entry.get("sha256", "")).lower()
    applied = sum(
        1 for patch in patches
        if blob[patch["offset"]:patch["offset"] + len(patch["replace"])] == patch["replace"]
    )
    intact = all(
        blob[patch["offset"]:patch["offset"] + len(patch["expect"])] == patch["expect"]
        for patch in patches
    )
    if applied == len(patches):
        item["state"] = "applied"
        item["reason"] = "补丁已全部生效。"
    elif digest != original:
        item["state"] = "mismatch"
        item["reason"] = "目标文件版本与补丁清单不符，已拒绝修改。"
    elif intact:
        item["state"] = "ready"
        item["reason"] = "校验通过，可以应用。"
    else:
        item["state"] = "partial"
        item["reason"] = "文件内容与预期不一致，已拒绝修改。"
    return item


def status(root: Path | str | None, manifest: list[dict] | None = None) -> dict:
    if root is None:
        return {"ok": False, "error": "未找到游戏目录，无法校验程序文件。"}
    root = Path(root)
    targets = manifest if manifest is not None else TARGETS
    return {
        "ok": True,
        "root": str(root),
        "running": game_running(),
        "backupDir": str(_backup_root(root)),
        "targets": [_inspect(root, entry) for entry in targets],
    }


def _consume(kind: str, root: Path, target_id: str, token: str):
    record = _TOKENS.pop(str(token), None)
    if (
        not record
        or record["kind"] != kind
        or record["root"] != str(root)
        or record["target"] != target_id
    ):
        raise PatchError("确认已失效，请重新发起操作。")
    if time.time() - record["at"] > TOKEN_TTL:
        raise PatchError("确认已超时，请重新发起操作。")


def prepare(root: Path | str, target_id: str, action: str = "apply",
            manifest: list[dict] | None = None) -> dict:
    if action not in ("apply", "restore"):
        raise PatchError("未知操作。")
    root = Path(root)
    entry = _entry(target_id, manifest)
    item = _inspect(root, entry)
    records = _records(root, target_id)
    if action == "apply":
        if item["state"] == "locked":
            raise PatchError(item["reason"])
        if item["state"] == "applied":
            raise PatchError("补丁已经应用，无需重复修改。")
        if item["state"] != "ready":
            raise PatchError(item["reason"])
    else:
        if not records:
            raise PatchError("没有可用的备份记录。")
        if not records[0]["_valid"]:
            raise PatchError("最新备份已损坏，无法回滚。")
    token = secrets.token_hex(12)
    _TOKENS[token] = {"kind": action, "root": str(root), "target": target_id, "at": time.time()}
    return {
        "ok": True,
        "token": token,
        "action": action,
        "target": target_id,
        "label": item["label"],
        "file": item["path"],
        "patchCount": item["patches"],
        "patchLabels": item["patchLabels"],
        "backupDir": str(_backup_root(root) / _stamp()) if action == "apply"
        else str(records[0]["_dir"]),
        "running": game_running(),
        "warnings": [
            "修改的是游戏程序文件，不是存档文件；改动对全局生效。",
            "应用前会把原文件移动到备份目录，请勿手动删除备份。",
            "补丁与当前游戏版本绑定，更新游戏后需要重新确认。",
        ],
    }


def _write_atomic(path: Path, blob: bytes):
    temp = path.with_name(path.name + ".jinshu-tmp")
    try:
        with open(temp, "wb") as handle:
            handle.write(blob)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        if temp.exists():
            try:
                temp.unlink()
            except OSError:
                pass


def apply(root: Path | str, target_id: str, token: str,
          manifest: list[dict] | None = None) -> dict:
    root = Path(root)
    _consume("apply", root, target_id, token)
    if game_running():
        raise PatchError("检测到游戏正在运行，请先退出游戏再修改。")
    entry = _entry(target_id, manifest)
    item = _inspect(root, entry)
    if item["state"] != "ready":
        raise PatchError(item["reason"])
    patches = _patches(entry)
    path = _target_file(root, entry)
    original = path.read_bytes()
    original_sha = _sha256(original)
    patched = bytearray(original)
    for patch in patches:
        at = patch["offset"]
        if patched[at:at + len(patch["expect"])] != patch["expect"]:
            raise PatchError("补丁点内容与预期不符，已中止。")
        patched[at:at + len(patch["replace"])] = patch["replace"]
    patched = bytes(patched)
    patched_sha = _sha256(patched)

    folder = _backup_root(root) / _stamp()
    folder.mkdir(parents=True, exist_ok=False)
    backup = folder / path.name
    shutil.move(str(path), str(backup))
    if not backup.is_file() or _sha256(backup.read_bytes()) != original_sha:
        raise PatchError("备份校验失败，已停止修改。")
    try:
        _write_atomic(path, patched)
        if _sha256(path.read_bytes()) != patched_sha:
            raise PatchError("写入后校验失败。")
    except BaseException:
        try:
            if path.exists():
                shutil.move(str(path), str(folder / f"failed-{path.name}"))
            shutil.move(str(backup), str(path))
        finally:
            pass
        raise
    record = {
        "schema": 1,
        "target": target_id,
        "label": item["label"],
        "file": path.name,
        "original_sha256": original_sha,
        "patched_sha256": patched_sha,
        "patches": [
            {
                "offset": patch["offset"],
                "expect": patch["expect"].hex(" "),
                "replace": patch["replace"].hex(" "),
                "label": patch["label"],
            }
            for patch in patches
        ],
        "backup": backup.name,
        "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    (folder / "record.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    return {
        "ok": True,
        "file": str(path),
        "backup": str(backup),
        "patches": len(patches),
        "message": "补丁已应用，原文件已移入备份目录。",
    }


def restore(root: Path | str, target_id: str, token: str,
            manifest: list[dict] | None = None) -> dict:
    root = Path(root)
    _consume("restore", root, target_id, token)
    if game_running():
        raise PatchError("检测到游戏正在运行，请先退出游戏再回滚。")
    entry = _entry(target_id, manifest)
    records = _records(root, target_id)
    if not records or not records[0]["_valid"]:
        raise PatchError("没有可用的备份记录。")
    record = records[0]
    backup = record["_backup"]
    path = _target_file(root, entry)
    original_sha = record["original_sha256"]
    if path.exists():
        shutil.move(str(path), str(record["_dir"] / f"patched-{_stamp()}-{path.name}"))
    try:
        shutil.move(str(backup), str(path))
        if _sha256(path.read_bytes()) != original_sha:
            raise PatchError("回滚后校验失败。")
    except BaseException:
        if backup.exists():
            try:
                shutil.move(str(backup), str(path))
            except OSError:
                pass
        raise
    (record["_dir"] / "restore.json").write_text(
        json.dumps({
            "restored": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "file": path.name,
            "sha256": original_sha,
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {"ok": True, "file": str(path), "message": "已从备份恢复原文件。"}


# ---------------------------------------------------------------------------
# 称号特效概率：直接改写游戏程序里 Chance() 判定所加载的概率常量。
#
# 逆向结论（V5.60C / jshyl5_game.exe）：
#   * 0x571540 = bool Chance(double percent)：rand()%1000/10 与 percent 比较。
#   * 每个称号特效触发点形如  fld dword [常量] / fstp qword [esp] / call Chance。
#   * 概率值是该 dword 浮点常量；要单独改动某个称号，就把它的
#     fld 指令操作数改为指向 .rdata 空档里我们写入的私有浮点，互不影响。
# ---------------------------------------------------------------------------

TITLE_TARGET_ID = "nick-chance"
TEXT_VA = 0x401000
TEXT_RAW = 0x400
RDATA_VA = 0x6D2000
RDATA_RAW = 0x2D1000
SCRATCH_VA = 0x6E2C80
SCRATCH_RAW = 0x2E1C80
SCRATCH_CAPACITY = 64
DATA_VA = 0x6D1000
DATA_RAW = 0x2D0200
DATA_SIZE = 0xCD0
CHECKSUM_VA = 0x6D13BC
DEFENSE_POPUP_KEY = "fix:6-defense-popup"
DEFENSE_POPUP_VA = 0x414242
# 触发后从防守方读取称号编号，与语笑嫣然的防守提示使用同一角色指针。
DEFENSE_POPUP_ORIGINAL = bytes.fromhex("8B 8D F4 ED FF FF")
DEFENSE_POPUP_FIXED = bytes.fromhex("8B 8D 0C EE FF FF")

_TITLE_TOKENS: dict[str, dict] = {}


def _va_to_off(va: int) -> int:
    if TEXT_VA <= va < TEXT_VA + 0x2CFCE8:
        return va - TEXT_VA + TEXT_RAW
    if RDATA_VA <= va < RDATA_VA + 0x1BB48:
        return va - RDATA_VA + RDATA_RAW
    if DATA_VA <= va < DATA_VA + DATA_SIZE:
        return va - DATA_VA + DATA_RAW
    raise PatchError("内部错误：地址不在可写范围内。")


def _repair_checksum(blob: bytearray) -> None:
    """同步游戏自校验值：整个文件字节和去掉该 4 字节字段后，写回该字段。"""
    off = _va_to_off(CHECKSUM_VA)
    rest = sum(blob) - sum(blob[off:off + 4])
    struct.pack_into("<I", blob, off, rest & 0xFFFFFFFF)


def _read_float(blob: bytes, va: int) -> float:
    return struct.unpack_from("<f", blob, _va_to_off(va))[0]


def _fld_operand(blob: bytes, fld_va: int) -> int:
    off = _va_to_off(fld_va)
    if blob[off:off + 2] != b"\xD9\x05":
        raise PatchError("补丁点结构不符，可能不是当前游戏版本。")
    return struct.unpack_from("<I", blob, off + 2)[0]


def _fadd_operand(blob: bytes, fadd_va: int) -> int:
    """累加型概率点：fadd dword ptr [常量]（D8 05 imm32）。"""
    off = _va_to_off(fadd_va)
    if blob[off:off + 2] != b"\xD8\x05":
        raise PatchError("补丁点结构不符，可能不是当前游戏版本。")
    return struct.unpack_from("<I", blob, off + 2)[0]


def _imm_offset(blob: bytes, imm_va: int) -> int:
    """整数概率初始化点：mov dword ptr [eax], imm32（C7 00 imm32）。"""
    off = _va_to_off(imm_va)
    if blob[off:off + 2] != b"\xC7\x00":
        raise PatchError("补丁点结构不符，可能不是当前游戏版本。")
    return off


def _target_path(root: Path) -> Path:
    return Path(root) / GAME_FILE


def _can_fix_patched_title(records: list[dict], digest: str) -> bool:
    return any(
        record["_valid"]
        and record.get("original_sha256") == GAME_SHA256
        and record.get("patched_sha256") == digest
        for record in records
    )


def _title_restore_record(records: list[dict], digest: str | None) -> dict | None:
    return next(
        (record for record in records if record.get("patched_sha256") == digest),
        records[0] if records else None,
    )


def _append_defense_popup_fix(blob: bytes, patches: list[dict], changes: list[dict]) -> None:
    off = _va_to_off(DEFENSE_POPUP_VA)
    if blob[off:off + len(DEFENSE_POPUP_ORIGINAL)] != DEFENSE_POPUP_ORIGINAL:
        raise PatchError("通微显化防御提示的指令与原版不符，可能已修复。")
    label = "修复防御触发时的称号提示"
    patches.append({
        "offset": off,
        "expect": DEFENSE_POPUP_ORIGINAL,
        "replace": DEFENSE_POPUP_FIXED,
        "label": label,
    })
    changes.append({
        "kind": "fix",
        "key": DEFENSE_POPUP_KEY,
        "id": 6,
        "name": TITLE_SITES[6]["name"],
        "label": label,
        "fromText": "读取攻击方称号",
        "toText": "读取防守方称号",
    })


def _site_label(tid: int, index: int, site: dict, total: int) -> str:
    label = SITE_LABELS.get((tid, index))
    if label:
        return label
    return "触发概率" if total == 1 else f"判定点 {index + 1}"


def _site_key(site: dict) -> tuple[str, int]:
    if "imm" in site:
        return "imm", site["imm"]
    if "fadd" in site:
        return "fadd", site["fadd"]
    return "fld", site["fld"]


def _site_owners() -> dict[tuple[str, int], dict[tuple[int, int], str]]:
    owners = {}
    for tid, title in TITLE_SITES.items():
        for index, site in enumerate(title["sites"]):
            owners.setdefault(_site_key(site), {})[tid, index] = f"#{tid} {title['name']}"
    return owners


def _site_unit(site: dict) -> str:
    return "百分点" if "fadd" in site else "%"


def _site_default(blob: bytes, site: dict, fallback: int) -> int:
    fallback = site.get("default", fallback)
    if "imm" in site:
        return fallback
    try:
        # fld/fadd 补丁只重定向操作数，登记的共享常量仍保存原值。
        original = _read_float(blob, site["const"])
        if 0 <= original <= 100:
            return round(original)
    except (PatchError, struct.error):
        pass
    return fallback


def _site_value(blob: bytes, site: dict, fallback: int) -> int:
    try:
        if "imm" in site:
            off = _imm_offset(blob, site["imm"])
            return struct.unpack_from("<I", blob, off + 2)[0]
        if "fadd" in site:
            operand = _fadd_operand(blob, site["fadd"])
            return int(round(_read_float(blob, operand)))
        operand = _fld_operand(blob, site["fld"])
        return int(round(_read_float(blob, operand)))
    except (PatchError, struct.error, ValueError, OverflowError):
        return fallback


def _parse_title_settings(settings) -> list[tuple[int, int | None, int]]:
    if not isinstance(settings, dict) or not settings:
        raise PatchError("修改参数无效。")
    parsed = []
    for key, value in settings.items():
        text = str(key)
        if text.startswith("gate:") or text == DEFENSE_POPUP_KEY:
            continue
        try:
            if ":" in text:
                tid_text, index_text = text.split(":", 1)
                tid = int(tid_text)
                index = int(index_text)
            else:
                tid = int(text)
                index = None
            pct = int(value)
        except (TypeError, ValueError) as exc:
            raise PatchError(f"修改参数无效：{key!r}") from exc
        if tid not in TITLE_SITES:
            raise PatchError(f"称号 #{tid} 不在可修改列表中。")
        sites = TITLE_SITES[tid]["sites"]
        if index is not None and not 0 <= index < len(sites):
            raise PatchError(f"称号 #{tid} 的判定点编号无效。")
        if not 0 <= pct <= 100:
            raise PatchError("概率必须是 0 到 100 之间的整数。")
        parsed.append((tid, index, pct))
    parsed.sort(key=lambda item: (item[0], -1 if item[1] is None else item[1]))
    return parsed


def _parse_gate_settings(settings) -> dict[str, bool]:
    """解析 gate:<称号编号>:<条件序号> 形式的隐藏条件开关。"""
    parsed: dict[str, bool] = {}
    for key, value in settings.items():
        text = str(key)
        if not text.startswith("gate:"):
            continue
        parts = text.split(":")
        if len(parts) != 3:
            raise PatchError(f"隐藏条件参数无效：{key!r}")
        try:
            tid = int(parts[1])
            index = int(parts[2])
            enabled = int(value)
        except (TypeError, ValueError) as exc:
            raise PatchError(f"隐藏条件参数无效：{key!r}") from exc
        gates = TITLE_GATES.get(tid) or []
        if not 0 <= index < len(gates):
            raise PatchError(f"称号 #{tid} 没有对应的隐藏条件。")
        if enabled not in (0, 1):
            raise PatchError("隐藏条件开关只能是 0 或 1。")
        parsed[text] = bool(enabled)
    return parsed


def title_catalog(root: Path | str) -> dict:
    """列出已被逆向定位的称号、其当前概率与默认概率。"""
    root = Path(root)
    path = _target_path(root)
    if not path.is_file():
        return {"ok": False, "error": "未找到 jshyl5_game.exe。"}
    blob = path.read_bytes()
    digest = _sha256(blob)
    patched = digest != GAME_SHA256
    if len(blob) != 3100160:
        return {"ok": False, "error": "游戏程序大小与预期不符，已拒绝修改。"}
    records = _records(root, TITLE_TARGET_ID)
    restore_record = _title_restore_record(records, digest)
    popup_off = _va_to_off(DEFENSE_POPUP_VA)
    popup_bytes = blob[popup_off:popup_off + len(DEFENSE_POPUP_ORIGINAL)]
    items = []
    owners = _site_owners()
    for tid in sorted(TITLE_SITES):
        info = TITLE_SITES[tid]
        site_list = []
        first_current = None
        for index, site in enumerate(info["sites"]):
            current = max(0, min(100, _site_value(blob, site, info["default"])))
            key = _site_key(site)
            if first_current is None:
                first_current = current
            site_list.append({
                "index": index,
                "key": f"{tid}:{index}",
                "label": _site_label(tid, index, site, len(info["sites"])),
                "kind": key[0],
                "unit": _site_unit(site),
                "current": current,
                "default": _site_default(blob, site, info["default"]) if patched else current,
                "sharedWith": [name for ref, name in owners[key].items() if ref != (tid, index)],
            })
        gates = []
        for gate_index, gate in enumerate(TITLE_GATES.get(tid) or []):
            expect = _hex_bytes(gate["expect"])
            replace = _hex_bytes(gate["replace"])
            try:
                gate_off = _va_to_off(gate["va"])
                current = blob[gate_off:gate_off + len(expect)]
            except PatchError:
                current = b""
            enabled = current == replace
            available = current in (expect, replace)
            gates.append({
                "key": f"gate:{tid}:{gate_index}",
                "label": gate["label"],
                "note": gate.get("note", ""),
                "enabled": enabled,
                "available": available,
                "conflict": not available,
            })
        items.append({
            "id": tid,
            "name": info["name"],
            "desc": info.get("desc", ""),
            "notes": TITLE_NOTES.get(tid, []),
            "default": info["default"],
            "current": first_current if first_current is not None else info["default"],
            "sites": len(info["sites"]),
            "siteList": site_list,
            "gates": gates,
        })
    return {
        "ok": True,
        "file": str(path),
        "patched": patched,
        "backupAvailable": bool(restore_record and restore_record["_valid"]),
        "defensePopup": {
            "key": DEFENSE_POPUP_KEY,
            "applied": popup_bytes == DEFENSE_POPUP_FIXED,
            "available": popup_bytes == DEFENSE_POPUP_ORIGINAL
            and (not patched or _can_fix_patched_title(records, digest)),
        },
        "running": game_running(),
        "titles": items,
    }


def _title_patches(blob: bytes, settings):
    """按 {称号编号: 百分比} 或 {"称号编号:判定点序号": 百分比} 生成补丁。"""
    patches = []
    changes = []
    slot = 0
    shared: dict[tuple[str, int], tuple[int, int, int]] = {}
    owners = _site_owners()
    gate_settings = _parse_gate_settings(settings)
    for tid, index, pct in _parse_title_settings(settings):
        info = TITLE_SITES[tid]
        sites = info["sites"]
        indices = [index] if index is not None else range(len(sites))
        for i in indices:
            site = sites[i]
            key = _site_key(site)
            label = _site_label(tid, i, site, len(sites))
            if key in shared:
                owner_tid, owner_index, owner_pct = shared[key]
                if owner_pct != pct:
                    owner_label = _site_label(
                        owner_tid, owner_index,
                        TITLE_SITES[owner_tid]["sites"][owner_index],
                        len(TITLE_SITES[owner_tid]["sites"]),
                    )
                    raise PatchError(
                        f"称号「{TITLE_SITES[owner_tid]['name']} · {owner_label}」与「{info['name']} · {label}」"
                        "共用同一判定点，概率必须设置为相同值。"
                    )
                continue
            shared[key] = (tid, i, pct)
            from_value = _site_value(blob, site, info["default"])
            if pct == from_value:
                continue
            if "imm" in site:
                off = _imm_offset(blob, site["imm"])
                expect = blob[off:off + 6]
                patches.append({
                    "offset": off,
                    "expect": expect,
                    "replace": b"\xC7\x00" + struct.pack("<I", pct),
                    "label": f"{info['name']} · {label} 概率常量",
                })
            else:
                if slot >= SCRATCH_CAPACITY:
                    raise PatchError("一次修改的判定点过多，请分批应用。")
                scratch_va = SCRATCH_VA + slot * 4
                scratch_off = SCRATCH_RAW + slot * 4
                slot += 1
                patches.append({
                    "offset": scratch_off,
                    "expect": b"\x00\x00\x00\x00",
                    "replace": struct.pack("<f", float(pct)),
                    "label": f"{info['name']} · {label} 私有概率常量",
                })
                if "fadd" in site:
                    off = _va_to_off(site["fadd"])
                    expect = blob[off:off + 6]
                    if expect[:2] != b"\xD8\x05":
                        raise PatchError("补丁点结构不符，已中止。")
                    patches.append({
                        "offset": off,
                        "expect": expect,
                        "replace": b"\xD8\x05" + struct.pack("<I", scratch_va),
                        "label": f"{info['name']} · {label} 概率累加",
                    })
                else:
                    off = _va_to_off(site["fld"])
                    expect = blob[off:off + 6]
                    if expect[:2] != b"\xD9\x05":
                        raise PatchError("补丁点结构不符，已中止。")
                    patches.append({
                        "offset": off,
                        "expect": expect,
                        "replace": b"\xD9\x05" + struct.pack("<I", scratch_va),
                        "label": f"{info['name']} · {label} 概率判定",
                    })
            changes.append({
                "kind": "pct",
                "key": f"{tid}:{i}",
                "id": tid,
                "name": info["name"],
                "label": label,
                "unit": _site_unit(site),
                "sharedWith": [name for ref, name in owners[key].items() if ref != (tid, i)],
                "from": from_value,
                "to": pct,
            })

    for key, enabled in sorted(gate_settings.items()):
        if not enabled:
            continue
        parts = key.split(":")
        tid = int(parts[1])
        gate_index = int(parts[2])
        gate = TITLE_GATES[tid][gate_index]
        off = _va_to_off(gate["va"])
        expect = _hex_bytes(gate["expect"])
        replace = _hex_bytes(gate["replace"])
        current = blob[off:off + len(expect)]
        if current == replace:
            continue
        if current != expect:
            raise PatchError(f"称号「{TITLE_SITES[tid]['name']}」的隐藏条件字节不符，已中止。")
        patches.append({
            "offset": off,
            "expect": expect,
            "replace": replace,
            "label": f"{TITLE_SITES[tid]['name']} · {gate['label']}",
        })
        changes.append({
            "kind": "gate",
            "key": key,
            "id": tid,
            "name": TITLE_SITES[tid]["name"],
            "label": gate["label"],
            "fromText": "原版限制",
            "toText": "已解除",
        })

    if settings.get(DEFENSE_POPUP_KEY, 0) not in (0, 1):
        raise PatchError("防御提示修复开关只能是 0 或 1。")
    chance_or_gate_changed = bool(changes)
    if settings.get(DEFENSE_POPUP_KEY):
        _append_defense_popup_fix(blob, patches, changes)
    if not chance_or_gate_changed:
        return patches, changes

    # 关闭游戏自校验：把“校验失败才报错”的条件跳转改为无条件跳到成功分支
    selfcheck_off = _va_to_off(0x54D35F)
    selfcheck_expect = blob[selfcheck_off:selfcheck_off + 6]
    if selfcheck_expect != b"\x0F\x84\xC9\xFE\xFF\xFF":
        raise PatchError("游戏自校验点结构不符，已中止。")
    patches.append({
        "offset": selfcheck_off,
        "expect": selfcheck_expect,
        "replace": b"\xE9\xCA\xFE\xFF\xFF\x90",
        "label": "关闭游戏自校验",
    })
    return patches, changes


def title_prepare(root: Path | str, settings, action: str = "apply") -> dict:
    """校验并暂存一次称号修改或回滚，返回确认令牌。"""
    if action not in ("apply", "fix-popup", "restore"):
        raise PatchError("未知操作。")
    root = Path(root)
    path = _target_path(root)
    if action == "restore":
        source_sha = _sha256(path.read_bytes()) if path.is_file() else None
        latest = _title_restore_record(_records(root, TITLE_TARGET_ID), source_sha)
        if not latest or not latest["_valid"]:
            raise PatchError("没有可用的备份记录，无法回滚。")
        token = secrets.token_hex(12)
        _TITLE_TOKENS[token] = {
            "kind": "title-restore",
            "root": str(root),
            "at": time.time(),
            "source_sha": source_sha,
            "backup_dir": latest["_dir"],
        }
        return {
            "ok": True,
            "token": token,
            "action": "restore",
            "target": TITLE_TARGET_ID,
            "file": str(path),
            "changes": [],
            "patchCount": 0,
            "siteCount": 0,
            "gateCount": 0,
            "changeCount": 0,
            "backupDir": str(latest["_dir"]),
            "running": game_running(),
            "warnings": ["回滚会恢复到此备份创建时的状态。"],
        }
    if not path.is_file():
        raise PatchError("未找到 jshyl5_game.exe。")
    blob = path.read_bytes()
    source_sha = _sha256(blob)
    if action == "fix-popup":
        if source_sha != GAME_SHA256 and not _can_fix_patched_title(_records(root, TITLE_TARGET_ID), source_sha):
            raise PatchError("当前文件与原版或已验证的补丁备份记录不符，无法应用提示修复。")
        patches, changes = [], []
        _append_defense_popup_fix(blob, patches, changes)
    else:
        if not isinstance(settings, dict) or not settings:
            raise PatchError("修改参数无效。")
        if source_sha != GAME_SHA256:
            raise PatchError("游戏程序已被改动或版本不符，请先回滚到原始文件。")
        patches, changes = _title_patches(blob, settings)
    if not changes:
        raise PatchError("没有需要应用的改动（所选概率与原值相同）。")
    site_count = sum(1 for change in changes if change.get("kind") == "pct")
    gate_count = sum(1 for change in changes if change.get("kind") == "gate")
    token = secrets.token_hex(12)
    backup_dir = _backup_root(root) / _stamp()
    _TITLE_TOKENS[token] = {
        "kind": "title-apply",
        "root": str(root),
        "at": time.time(),
        "patches": patches,
        "changes": changes,
        "source_sha": source_sha,
        "backup_dir": backup_dir,
    }
    return {
        "ok": True,
        "token": token,
        "action": "apply",
        "target": TITLE_TARGET_ID,
        "file": str(path),
        "changes": changes,
        "patchCount": len(patches),
        "siteCount": site_count,
        "gateCount": gate_count,
        "changeCount": len(changes),
        "backupDir": str(backup_dir),
        "running": game_running(),
        "warnings": [
            "游戏程序修改对所有存档生效。",
            "这次修复会保留当前的称号概率。" if action == "fix-popup" else "确认所选的称号修改后再应用。",
            "应用前会把当前程序移动到备份目录，可从该备份恢复。",
        ],
    }


def _consume_title(root: Path, token: str) -> dict:
    record = _TITLE_TOKENS.pop(str(token), None)
    if not record or record["root"] != str(root):
        raise PatchError("确认已失效，请重新发起操作。")
    if time.time() - record["at"] > TOKEN_TTL:
        raise PatchError("确认已超时，请重新发起操作。")
    return record


def title_apply(root: Path | str, token: str) -> dict:
    root = Path(root)
    record = _consume_title(root, token)
    if record["kind"] != "title-apply":
        raise PatchError("操作类型不匹配。")
    if game_running():
        raise PatchError("检测到游戏正在运行，请先退出游戏再修改。")
    path = _target_path(root)
    original = path.read_bytes()
    source_sha = record["source_sha"]
    if _sha256(original) != source_sha:
        raise PatchError("游戏程序在确认前发生变化，请重新发起操作。")
    patched = bytearray(original)
    for patch in record["patches"]:
        at = patch["offset"]
        if patched[at:at + len(patch["expect"])] != patch["expect"]:
            raise PatchError("补丁点内容与预期不符，已中止。")
        patched[at:at + len(patch["replace"])] = patch["replace"]
    _repair_checksum(patched)
    patched = bytes(patched)

    patched_sha = _sha256(patched)
    folder = record["backup_dir"]
    folder.mkdir(parents=True, exist_ok=False)
    backup = folder / path.name
    shutil.move(str(path), str(backup))
    try:
        if _sha256(backup.read_bytes()) != source_sha:
            raise PatchError("备份校验失败，已停止修改。")
        _write_atomic(path, patched)
        if _sha256(path.read_bytes()) != patched_sha:
            raise PatchError("写入后校验失败。")
        manifest = {
            "schema": 1,
            "target": TITLE_TARGET_ID,
            "label": "称号特效概率",
            "file": path.name,
            "original_sha256": source_sha,
            "patched_sha256": patched_sha,
            "changes": record["changes"],
            "backup": backup.name,
            "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        _write_atomic(folder / "record.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
    except BaseException:
        try:
            if path.exists():
                shutil.move(str(path), str(folder / f"failed-{path.name}"))
            shutil.move(str(backup), str(path))
        finally:
            pass
        raise
    return {
        "ok": True,
        "file": str(path),
        "backup": str(backup),
        "changes": record["changes"],
        "message": "称号修改已应用，修改前的程序已移入备份目录。",
    }


def title_restore(root: Path | str, token: str) -> dict:
    root = Path(root)
    record = _consume_title(root, token)
    if record["kind"] != "title-restore":
        raise PatchError("操作类型不匹配。")
    if game_running():
        raise PatchError("检测到游戏正在运行，请先退出游戏再回滚。")
    path = _target_path(root)
    source_sha = _sha256(path.read_bytes()) if path.is_file() else None
    if source_sha != record["source_sha"]:
        raise PatchError("游戏程序在确认前发生变化，请重新发起回滚。")
    latest = _title_restore_record(_records(root, TITLE_TARGET_ID), source_sha)
    if not latest or not latest["_valid"] or latest["_dir"] != record["backup_dir"]:
        raise PatchError("备份记录已变化，请重新发起回滚。")
    backup = latest["_backup"]
    if path.exists():
        shutil.move(str(path), str(latest["_dir"] / f"patched-{_stamp()}-{path.name}"))
    shutil.move(str(backup), str(path))
    if _sha256(path.read_bytes()) != latest["original_sha256"]:
        raise PatchError("回滚后校验失败。")
    message = "已恢复原始游戏程序。" if latest["original_sha256"] == GAME_SHA256 else "已恢复到应用修复前的游戏程序。"
    return {"ok": True, "file": str(path), "message": message}
