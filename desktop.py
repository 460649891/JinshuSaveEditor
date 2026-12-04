"""Desktop shell for the web-based save editor (pywebview + WebView2)."""

from __future__ import annotations

import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import sys
import threading
import traceback

import webview

import JinshuSaveEditor as save
import game_patch
from game_data import GameTables, find_game_root, skill_names

APP_TITLE = "金书红颜录 · 存档校订"
SLOTS = save.SLOTS
EMPTY = save.EMPTY
REQ_LABELS = {
    0x78: "需内力", 0x7A: "需攻击", 0x7C: "需轻功", 0x7E: "需用毒",
    0x80: "需医疗", 0x82: "需解毒", 0x84: "需拳掌", 0x86: "需御剑",
    0x88: "需兵器", 0x8A: "需指腿", 0x8C: "需暗毒", 0x8E: "需资质",
}
ENERGY_LABELS = {"-1": "不限", "0": "阳", "1": "阴", "2": "调和", "3": "特殊"}


def resource_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent


def save_directory() -> Path:
    return save.ROOT.parent / "save"


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def serve_directory(directory: Path):
    """Serve the built front-end over loopback so ES modules load reliably."""
    handler = functools.partial(_QuietHandler, directory=str(directory))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]


def describe_requirements(model, item_id):
    info = model.item_requirements(item_id)
    parts = []
    if info["exclusive"] != EMPTY:
        parts.append(f"专属 #{info['exclusive']}")
    if info["energy_kind"] != EMPTY:
        parts.append("内力 " + ENERGY_LABELS.get(str(info["energy_kind"]), str(info["energy_kind"])))
    if info["sect"] != EMPTY:
        parts.append(f"门派 #{info['sect']}")
    for offset, label in REQ_LABELS.items():
        value = info.get(offset, 0)
        if value:
            parts.append(f"{label.replace('需', '')} {value}")
    return parts


def item_unlocked(model, item_id):
    if item_id == EMPTY:
        return True
    info = model.item_requirements(item_id)
    return (
        info["exclusive"] == EMPTY
        and info["energy_kind"] == EMPTY
        and info["sect"] == EMPTY
        and all(info.get(offset, 0) == 0 for offset in save.ITEM_REQ_OFFSETS)
    )


def error(message, **extra):
    return {"ok": False, "error": str(message), **extra}


class Api:
    def __init__(self, initial_path: str | None = None):
        self.model = None
        self.tables = None
        self.path: Path | None = None
        self.game_root: Path | None = None
        self._skills: dict[int, str] = {}
        self.initial_path = initial_path
        self._role_names: dict[int, str] = {}
        self._cache: dict[int, dict] = {}
        self._skill_list = None

    # -- helpers ---------------------------------------------------------
    def _load(self, path: Path):
        path = Path(path).resolve()
        model = save.GameSave(path.read_bytes())
        root = find_game_root(path) or self.game_root
        skills = skill_names(model)
        tables = None
        warning = ""
        if root is not None:
            try:
                tables = GameTables(root, model)
            except (save.SaveError, OSError) as exc:
                warning = f"游戏资料读取失败：{exc}"
        else:
            warning = "未找到游戏目录，称号、天赋与套装资料不可用。"
        self.model = model
        self.path = path
        self.game_root = root
        self.tables = tables
        self._skills = skills
        self._role_names = {rid: name for rid, name, _title in model.roles()}
        self._cache = {}
        self._skill_list = None
        return {"ok": True, "snapshot": self._snapshot(), "warning": warning}

    def _snapshot(self):
        roles = [
            {"id": rid, "name": name, "title": title}
            for rid, name, title in self.model.roles()
        ]
        return {
            "path": str(self.path) if self.path else "",
            "name": self.path.name if self.path else "",
            "roles": roles,
            "counts": {
                "roles": self.model.role_count,
                "items": self.model.item_count,
                "skills": self.model.skill_count(),
            },
        }

    def _skill_name(self, skill_id):
        if skill_id <= 0:
            return "无"
        return self._skills.get(skill_id, self.tables.skill_name(skill_id) if self.tables else f"技能 #{skill_id}")

    def _talent_info(self, talent_id):
        if talent_id <= 0:
            return None
        talent = self.tables.talent(talent_id) if self.tables else None
        return {
            "id": talent_id,
            "name": talent.name if talent else self._skill_name(talent_id),
            "desc": talent.desc if talent else "",
            "effects": list(talent.effects) if talent else [],
            "detail": talent.detail if talent else "",
        }

    def _skill_info(self, skill_id):
        if skill_id <= 0:
            return None
        return {
            "id": skill_id,
            "name": self._skill_name(skill_id),
            "effect": self.tables.skill_effect_text(skill_id) if self.tables else "",
        }

    def _skill_power(self, skill_id):
        if skill_id <= 0 or self.tables is None:
            return 0
        return self.tables.skill_power(skill_id)

    def _suit_payload(self, equipment):
        if self.tables is None:
            return None
        record = self.tables.suit_for(tuple(equipment))
        if record is None:
            return None
        return {
            "name": record.name,
            "pieces": [
                {"slot": SLOTS[index], "name": self.model.item_name(item_id)}
                for index, item_id in enumerate(equipment)
            ],
            "bonuses": [
                {"label": label, "value": value}
                for label, value in zip(
                    ("攻击", "防御", "轻功", "拳掌", "御剑", "兵器", "指腿", "暗毒"),
                    record.bonuses,
                ) if value
            ],
            "inner": self._skill_info(record.inner) if record.inner > 0 else None,
            "light": self._skill_info(record.light) if record.light > 0 else None,
            "talent": self._talent_info(record.talent),
        }

    def _title_info(self, effect_id):
        if effect_id == EMPTY:
            return None
        effect = self.tables.title_effect(effect_id) if self.tables else None
        return {
            "id": effect_id,
            "name": effect.name if effect else f"称号特效 #{effect_id}",
            "desc": effect.desc if effect else "",
            "hasChance": effect.has_chance if effect else False,
        }

    # -- public API ------------------------------------------------------
    def bootstrap(self):
        try:
            saves = []
            folder = save_directory()
            if folder.is_dir():
                for item in sorted(folder.glob("*.zx5")):
                    stat = item.stat()
                    saves.append({
                        "path": str(item),
                        "name": item.name,
                        "size": stat.st_size,
                        "mtime": int(stat.st_mtime),
                    })
            return {
                "ok": True,
                "title": APP_TITLE,
                "directory": str(folder),
                "gameRoot": str(self.game_root) if self.game_root else "",
                "saves": saves,
                "initialPath": self.initial_path or "",
            }
        except OSError as exc:
            return error(exc)

    def open_dialog(self):
        try:
            window = webview.windows[0]
            result = window.create_file_dialog(
                webview.FileDialog.OPEN,
                directory=str(save_directory()),
                file_types=("金书存档 (*.zx5;*.z5)", "所有文件 (*.*)"),
            )
            if not result:
                return {"ok": False, "cancelled": True}
            return self.open_save(result[0])
        except Exception as exc:  # noqa: BLE001 - surfaced to the UI
            return error(exc)

    def open_save(self, path):
        try:
            return self._load(Path(path))
        except (save.SaveError, OSError) as exc:
            return error(exc)
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            return error(exc)

    def role(self, role_id):
        if self.model is None:
            return error("尚未打开存档。")
        try:
            role_id = int(role_id)
            if role_id in self._cache:
                return {"ok": True, "role": self._cache[role_id]}
            details = self.model.role_details(role_id)
            equipment = list(details["equipment"])
            arts = list(details["arts"])
            suit = self._suit_payload(equipment)
            payload = {
                "id": role_id,
                "name": details["name"],
                "title": details["title"],
                "hp": details["hp"],
                "maximum": details["maximum"],
                "titleEffect": details["title_effect"],
                "talent": details["talent"],
                "inner": details["inner"],
                "light": details["light"],
                "specialty": details["specialty"],
                "equipment": equipment,
                "equipmentNames": [self.model.item_name(item_id) for item_id in equipment],
                "arts": arts,
                "artsNames": [self._skill_name(value) if value else "" for value in arts],
                "artsPower": [self._skill_power(value) for value in arts],
                "innerName": self._skill_name(details["inner"]),
                "lightName": self._skill_name(details["light"]),
                "innerInfo": self._skill_info(details["inner"]),
                "lightInfo": self._skill_info(details["light"]),
                "specialtyName": self._skill_name(details["specialty"]),
                "specialtyPower": self._skill_power(details["specialty"]),
                "specialtyPowerEffective": round(self._skill_power(details["specialty"]) * 1.2),
                "talentInfo": self._talent_info(details["talent"]),
                "titleInfo": self._title_info(details["title_effect"]),
                "suit": suit,
            }
            self._cache[role_id] = payload
            return {"ok": True, "role": payload}
        except (save.SaveError, ValueError) as exc:
            return error(exc)

    def suit(self, equipment):
        if self.model is None:
            return error("尚未打开存档。")
        try:
            return {"ok": True, "suit": self._suit_payload([int(value) for value in equipment])}
        except (save.SaveError, ValueError) as exc:
            return error(exc)

    def equipment(self, slot):
        if self.model is None:
            return error("尚未打开存档。")
        try:
            slot = int(slot)
            rows = []
            for item_id, name in self.model.equipment(slot):
                if item_id == EMPTY:
                    rows.append({"id": EMPTY, "name": "未装备", "unlocked": True, "requirements": []})
                    continue
                requirements = describe_requirements(self.model, item_id)
                rows.append({
                    "id": item_id,
                    "name": name,
                    "unlocked": item_unlocked(self.model, item_id),
                    "requirements": requirements,
                })
            return {"ok": True, "slot": slot, "items": rows}
        except (save.SaveError, ValueError) as exc:
            return error(exc)

    def talents(self):
        if self.tables is None:
            return {"ok": True, "talents": []}
        return {
            "ok": True,
            "talents": [
                {
                    "id": talent.id,
                    "name": talent.name,
                    "desc": talent.desc,
                    "documented": talent.documented,
                    "effects": list(talent.effects),
                    "detail": talent.detail,
                }
                for talent in self.tables.talent_choices()
            ],
        }

    def talent(self, talent_id):
        if self.model is None:
            return error("尚未打开存档。")
        try:
            return {"ok": True, "talent": self._talent_info(int(talent_id))}
        except ValueError as exc:
            return error(exc)

    def titles(self):
        if self.tables is None:
            return {"ok": True, "titles": []}
        return {
            "ok": True,
            "titles": [
                {
                    "id": item.id,
                    "name": item.name,
                    "desc": item.desc,
                    "hasChance": item.has_chance,
                    "percentages": list(item.percentages),
                }
                for item in self.tables.title_choices()
            ],
        }

    def skills(self):
        if self._skill_list is not None:
            return {"ok": True, "skills": self._skill_list}
        if self.model is None:
            return error("尚未打开存档。")
        items = sorted(self._skills.items())
        self._skill_list = [
            {"id": skill_id, "name": name, "power": self._skill_power(skill_id)}
            for skill_id, name in items
        ]
        return {"ok": True, "skills": self._skill_list}

    def save(self, overwrite, edits, unlocked_items):
        if self.model is None:
            return error("尚未打开存档。")
        overwrite = bool(overwrite)
        if overwrite:
            destination = self.path
        else:
            try:
                window = webview.windows[0]
                folder = str(self.path.parent) if self.path else str(save_directory())
                stem = self.path.stem if self.path else "jshyl_save"
                result = window.create_file_dialog(
                    webview.FileDialog.SAVE,
                    directory=folder,
                    save_filename=f"{stem}-修改.zx5",
                    file_types=("金书存档 (*.zx5)",),
                )
                if not result:
                    return {"ok": False, "cancelled": True}
                destination = Path(result if isinstance(result, str) else result[0])
            except Exception as exc:  # noqa: BLE001
                return error(exc)
            if destination.exists():
                return error("同名文件已存在，请换一个文件名。")

        base = self.model
        current = base
        edited_ids = []
        unlocked = sorted({int(item) for item in (unlocked_items or [])})
        try:
            for edit in edits or []:
                role_id = int(edit["role_id"])
                edited_ids.append(role_id)
                blob = current.with_edits(
                    role_id,
                    int(edit["hp"]),
                    int(edit["maximum"]),
                    tuple(int(value) for value in edit["equipment"]),
                    str(edit["title"]),
                    int(edit["titleEffect"]),
                    int(edit["talent"]),
                    (),
                    specialty=int(edit["specialty"]),
                    arts=[int(value) for value in edit["arts"]],
                )
                current = save.GameSave(blob)
            if unlocked:
                current = save.GameSave(current.with_unlocked_items(unlocked))
            if current.blob == base.blob:
                return error("没有需要保存的改动。")

            allowed = []
            for role_id in edited_ids:
                allowed.extend(base.allowed_ranges_for(role_id, ()))
            if unlocked:
                allowed.extend(base.allowed_ranges_for(0, unlocked))

            checked, backup = save.write_verified(
                destination, base, current.blob, allowed, overwrite,
            )
        except (save.SaveError, OSError, ValueError, KeyError) as exc:
            return error(exc)

        self.model = checked
        self.path = destination
        self._cache = {}
        return {
            "ok": True,
            "snapshot": self._snapshot(),
            "backup": backup.name if backup else "",
        }

    # -- 游戏程序补丁 ------------------------------------------------------
    def _patch_root(self):
        root = self.game_root or find_game_root(self.path)
        if root is None:
            raise game_patch.PatchError("未找到游戏目录，无法校验程序文件。")
        return root

    def patch_status(self):
        try:
            return game_patch.status(self._patch_root())
        except (OSError, ValueError, game_patch.PatchError) as exc:
            return {"ok": False, "error": str(exc)}

    def patch_prepare(self, target_id, action="apply"):
        try:
            return game_patch.prepare(self._patch_root(), str(target_id), str(action))
        except (OSError, ValueError, game_patch.PatchError) as exc:
            return {"ok": False, "error": str(exc)}

    def patch_apply(self, target_id, token):
        try:
            return game_patch.apply(self._patch_root(), str(target_id), str(token))
        except (OSError, ValueError, game_patch.PatchError) as exc:
            return {"ok": False, "error": str(exc)}

    def patch_restore(self, target_id, token):
        try:
            return game_patch.restore(self._patch_root(), str(target_id), str(token))
        except (OSError, ValueError, game_patch.PatchError) as exc:
            return {"ok": False, "error": str(exc)}

    # -- 称号特效概率 ----------------------------------------------------
    def title_patch_catalog(self):
        try:
            return game_patch.title_catalog(self._patch_root())
        except (OSError, ValueError, game_patch.PatchError) as exc:
            return {"ok": False, "error": str(exc)}

    def title_patch_prepare(self, settings, action="apply"):
        try:
            return game_patch.title_prepare(self._patch_root(), settings, str(action))
        except (OSError, ValueError, game_patch.PatchError, TypeError) as exc:
            return {"ok": False, "error": str(exc)}

    def title_patch_apply(self, token):
        try:
            return game_patch.title_apply(self._patch_root(), str(token))
        except (OSError, ValueError, game_patch.PatchError) as exc:
            return {"ok": False, "error": str(exc)}

    def title_patch_restore(self, token):
        try:
            return game_patch.title_restore(self._patch_root(), str(token))
        except (OSError, ValueError, game_patch.PatchError) as exc:
            return {"ok": False, "error": str(exc)}


    def quit(self):
        try:
            webview.windows[0].destroy()
        except Exception:  # noqa: BLE001
            pass


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    initial = None
    for argument in argv[1:]:
        if argument.lower().endswith((".zx5", ".z5")):
            initial = str(Path(argument).resolve())
            break
    dist = resource_root() / "web" / "dist" / "index.html"
    if not dist.is_file():
        raise SystemExit(f"未找到前端构建文件：{dist}")
    server, port = serve_directory(dist.parent)
    api = Api(initial)
    webview.create_window(
        APP_TITLE,
        url=f"http://127.0.0.1:{port}/index.html",
        js_api=api,
        width=1280,
        height=840,
        min_size=(1000, 680),
        background_color="#0d1210",
        text_select=True,
    )
    try:
        webview.start(debug=bool(os.environ.get("JINSHU_DEBUG")))
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
