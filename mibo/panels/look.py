"""The look panel: the character in use, chosen whole (its personality, its name and its figure at once) from Mibo, the packs
added (skills/characters.py) and the one a person wrote themselves before 0.6.0, that a model was once connected, and a
check that the saved model still answers."""
from __future__ import annotations

import asyncio
import os
import threading
from pathlib import Path

from fastapi import Request

from mibo.config import setup_wizard as sw
from mibo.config import setupform
from mibo.model import abilities
from mibo.panels import vrm
from mibo.skills import characters as packs
from mibo.skills import market, packcheck
from mibo.store import settingsfile
from mibo.store.appfiles import ASSETS, app_settings, read_json, save_app_settings
from mibo.text import i18n, langs

ERRORS: frozenset[str] = frozenset({"invalid_lang"})
# Seconds; the model save waits as long for the same probe.
CHECK_S = 20
# The person's own character, written in the app before 0.6.0: its figure is its 3D model where it has one
# (panels/vrm.py), else Mibo's.
CUSTOM = "custom"


def _desktop(workspace) -> Path:
    return workspace.home / "runtime" / "desktop"


def lang_of(values: dict) -> str:
    return langs.normalize(values.get("AGENT_LANG")) or langs.detect()


def _name_line(name: str, lang: str) -> str:
    return sw.NAME_LINE.get(lang, sw.NAME_LINE["en"]).format(name=name)


def chosen(workspace, values: dict) -> str:
    """Which character the home is: Mibo or a pack by its persona.txt, else the person's own.
    A new home, with no persona and no name yet, is Mibo."""
    card = workspace.home / "persona.txt"
    if card.is_file():
        origin = packs.origin(workspace.home, card.read_text(encoding="utf-8"), values.get("PERSONA_AVATAR", "").strip())
        return origin[0] if origin and origin[0] != sw.TEMPLATE else CUSTOM
    return sw.MIBO if values.get("PERSONA_NAME", "").strip() in ("", sw.MIBO_NAME) else CUSTOM


def _theirs(own: dict, lang: str) -> bool:
    """Whether a kept character is the person's own writing: a shipped text never was."""
    about = own.get("about", "")
    return not (packs.ours(about) or packs.ours(_name_line(own.get("name", ""), lang) + "\n" + about))


def own_character(workspace, values: dict, now: str) -> dict | None:
    """The person's own character: as the home is now when it is the one in use,
    else as kept when another was chosen; None before there is one."""
    kept = app_settings(_desktop(workspace)).get("custom") or {}
    if now == CUSTOM:
        name = values.get("PERSONA_NAME", "").strip()
        lines = workspace.persona()["text"].split("\n")
        # A first line the app wrote names it; the rest is the person's own words.
        if lines and lines[0].strip() == _name_line(name, lang_of(values)):
            lines = lines[1:]
        return {"name": name, "about": "\n".join(lines).strip()}
    if kept.get("name") and _theirs(kept, lang_of(values)):
        return {"name": kept["name"], "about": kept.get("about", "")}
    return None


def pet_figure(desktop: Path, config: dict) -> str:
    """Which figure the pet is, as the page names it: a pack's own while it is kept, the 3D model of one's own character
    while that is (the pet shows Mibo where it cannot be drawn, petmodel.js), else Mibo's."""
    home = desktop.parents[1]
    for key in (app_settings(desktop).get("pet"), config.get("PERSONA_AVATAR", "").strip()):
        if key == sw.MIBO or (key == vrm.KEY and vrm.present(desktop)) or (key and packs.get(home, key)):
            return key
    return sw.MIBO


def color(home: Path, figure: str) -> str:
    """The tint behind the face of the figure `figure`, "" for the interface's own."""
    pack = packs.get(home, figure) if figure else None
    return pack.color if pack else ""


def _row(pack: packs.Pack, lang: str) -> dict:
    name, line, _ = pack.said(lang)
    return {"key": pack.key, "name": name, "line": line, "license": pack.license, "author": pack.author,
            "source": pack.source, "color": pack.color, "ours": pack.origin == packs.OURS,
            "origin": "" if pack.origin == packs.OURS else pack.origin,
            **({"model": read_json(pack.folder / "meta.json")} if "meta.json" in pack.files else {})}


def characters(workspace, lang: str = "") -> dict:
    """Mibo, the packs added and the person's own, the one in use, its name and its figure; and the packs of the app's own
    not added, each with its size."""
    values = workspace.config()
    lang = langs.normalize(lang) or i18n.lang(values)
    now = chosen(workspace, values)
    name = values.get("PERSONA_NAME", "").strip()
    kept = packs.kept(workspace.home)
    rows = [{"key": sw.MIBO, "name": sw.MIBO_NAME, "line": i18n.t("characters.miboLine", lang)},
            *(_row(pack, lang) for pack in kept)]
    for row in rows:
        if row["key"] == now and name:
            row["name"] = name
    own = own_character(workspace, values, now)
    model = vrm.state(_desktop(workspace))
    figure = pet_figure(_desktop(workspace), values)
    if own:
        # Its model by the still of its head once there is one, else the figure it is seen with, else Mibo.
        own["figure"] = vrm.KEY if model["face"] else figure if now == CUSTOM else sw.MIBO
    have = {pack.key for pack in kept}
    return {"chosen": now, "set": (workspace.home / "persona.txt").is_file(), "name": name, "figure": figure,
            "color": color(workspace.home, figure), "characters": rows, "custom": own,
            "offered": [{**_row(pack, lang), "size": packs.listed()[pack.key]["size"]} for pack in packs.offered()
                        if pack.key not in have],
            "picture": workspace.own_avatar_version(), "model": model}


def _wear(workspace, key: str, text: str, name: str, picture: str) -> None:
    """The home is the character `key` from here on: its words, its name, its picture and the pet's figure at once."""
    packs.back_up_persona(workspace.home)
    sw.write_text(workspace.home, text)
    settingsfile.write(workspace.home, {"PERSONA_NAME": name, "PERSONA_AVATAR": picture})
    save_app_settings(_desktop(workspace), pet=key)


def choose(workspace, key: str, lang: str = "") -> dict:
    """Make the home one of the characters. The person's own is kept aside while another is in use, and the one in use
    before is remembered for `remove`."""
    desktop = _desktop(workspace)
    with workspace.setup_lock:
        values = workspace.config()
        spoken = lang_of(values)
        now = chosen(workspace, values)
        own = own_character(workspace, values, now)
        pack = packs.get(workspace.home, key)
        if key != sw.MIBO and not pack and not (key == CUSTOM and own):
            raise ValueError("invalid_character")
        if key != now:
            save_app_settings(desktop, before=now)
        if own and now == CUSTOM and _theirs(own, spoken):
            # With the figure it was seen with: a pack's, where a home of 0.5.0 had its text edited by hand.
            save_app_settings(desktop, custom={**own, "wore": values.get("PERSONA_AVATAR", "").strip()})
        name = values.get("PERSONA_NAME", "").strip() if key == now else ""
        if key == CUSTOM:
            wore = str((app_settings(desktop).get("custom") or {}).get("wore") or "")
            picture = sw.OWN_AVATAR if sw.own_avatar(workspace.home) else wore if packs.get(workspace.home, wore) else ""
            # The words name it themselves, or a first line does.
            text = own["about"] if own["name"] in own["about"] else _name_line(own["name"], spoken) + "\n" + own["about"]
            _wear(workspace, key, text + "\n", own["name"], picture)
        elif pack:
            name = name or pack.said(spoken)[0]
            _wear(workspace, key, packs.persona_text(pack, spoken, name=name), name, key)
        else:
            name = name or sw.MIBO_NAME
            # A picture the person gave Mibo itself stays.
            picture = values.get("PERSONA_AVATAR", "").strip() if now == sw.MIBO else ""
            text = sw.persona_text(key, name=name, lang=spoken, admin_name=values.get("ADMIN_NAME", ""),
                                   admin_relationship=values.get("ADMIN_RELATIONSHIP", ""))
            _wear(workspace, key, text, name, picture if picture == sw.OWN_AVATAR else "")
        workspace.character.reload()
    workspace.figure_changed()
    return characters(workspace, lang)


def remove(workspace, key: str, lang: str = "") -> dict:
    """Take a pack, or the person's own character, away; one in use gives way to the one before it."""
    desktop = _desktop(workspace)
    listed = characters(workspace)
    there = {row["key"] for row in listed["characters"]} - {sw.MIBO} | ({CUSTOM} if listed["custom"] else set())
    if key not in there:
        raise ValueError("character_gone")
    if listed["chosen"] == key:
        before = app_settings(desktop).get("before")
        choose(workspace, before if before in there and before != key else sw.MIBO)
    if key != CUSTOM:
        # One's own character seen with this pack's figure is Mibo's from here on, or the next start would bring it back.
        if workspace.config().get("PERSONA_AVATAR", "").strip() == key:
            settingsfile.write(workspace.home, {"PERSONA_AVATAR": ""})
        if app_settings(desktop).get("pet") == key:
            save_app_settings(desktop, pet=listed["chosen"])
        packs.remove(workspace.home, key)
    else:
        # Its picture is the one in the home, unless Mibo was given it.
        if workspace.config().get("PERSONA_AVATAR", "").strip() != sw.OWN_AVATAR:
            for kind in sw.OWN_AVATAR_TYPES:
                (workspace.home / f"avatar.{kind}").unlink(missing_ok=True)
        vrm.remove(desktop)
        save_app_settings(desktop, custom=None)
    workspace.figure_changed()
    return characters(workspace, lang)


def export(workspace) -> tuple[str, bytes]:
    """(file name, zip) of the person's own character as a pack (data/characters/README.md)."""
    values = workspace.config()
    own = own_character(workspace, values, chosen(workspace, values))
    if not own:
        raise ValueError("character_gone")
    key = packs.slug(own["name"])
    line = packcheck.line(own["about"].split("\n")[0], packcheck.LINE)
    files = {packs.FILE: packs.compose({"name": key, "title": own["name"], "description": line}, own["about"])}
    if picture := sw.own_avatar(workspace.home):
        files[f"face{picture.suffix}"] = picture.read_bytes()
    kept = vrm.folder(_desktop(workspace))
    for name, called in (("model.vrm", packcheck.MODEL), ("face.webp", "figure.webp")):
        if path := vrm.kept_file(kept, name):
            files[called] = path.read_bytes()
    return f"{key}.zip", market.zip_of(key, files)


def speak(workspace, lang: str) -> None:
    """The character's language chosen before a model is connected; the screens speak it too, until Settings › Language
    picks another for them. A character under its own name takes the one it has in that language."""
    with workspace.setup_lock:
        values = workspace.config()
        now = chosen(workspace, values)
        pack = packs.get(workspace.home, now)
        named = (now != CUSTOM and (workspace.home / "persona.txt").is_file()
                 and values.get("PERSONA_NAME", "").strip() in (pack.names if pack else {sw.MIBO_NAME}))
        settingsfile.write(workspace.home, {"AGENT_LANG": lang, "UI_LANG": lang, **({"PERSONA_NAME": ""} if named else {})})
        if named:
            choose(workspace, now)


def names(workspace, lang: str) -> list[dict]:
    """The characters as the pet's own menu names them, in `lang`. The one in use is
    keyed by its figure, which the menu ticks; the others "character:<key>"."""
    listed = characters(workspace, lang)
    rows = [(row["key"], row["name"]) for row in listed["characters"]]
    if listed["custom"]:
        rows.append((CUSTOM, listed["custom"]["name"]))
    return [{"key": listed["figure"] if key == listed["chosen"] else f"character:{key}", "name": name}
            for key, name in rows]


def face(desktop: Path, key: str) -> Path | None:
    """The picture a character's round face is cut from, its head in the square at the top left, by its key in
    `names`; None for one that has none."""
    key = key.removeprefix("character:")
    if key == sw.MIBO:
        return ASSETS.parent / "mibo-face.png"
    return vrm.kept_file(vrm.folder(desktop) if key == CUSTOM else packs.folder(desktop.parents[1]) / key, "face.webp")


def choose_figure(workspace, key: str) -> None:
    """The pet's menu: a character not in use, chosen off the window's thread, as
    restarting the character takes a moment."""
    if key.startswith("character:"):
        threading.Thread(target=choose, args=(workspace, key.partition(":")[2]), daemon=True).start()


def mount(app, workspace, body) -> None:
    desktop = workspace.home / "runtime" / "desktop"

    @app.get("/api/look")
    async def read_look():
        return {"toured": bool((await asyncio.to_thread(app_settings, desktop)).get("toured"))}

    @app.get("/api/characters")
    async def read_characters(lang: str = ""):
        return await asyncio.to_thread(characters, workspace, lang)

    @app.post("/api/character")
    async def choose_character(request: Request):
        payload = await body(request)
        return await asyncio.to_thread(choose, workspace, str(payload.get("key") or ""), str(payload.get("lang") or ""))

    @app.post("/api/look/toured")
    async def toured(request: Request):
        # A model was connected: the start is over (app.js; read by welcome.settle_keeping at the next start).
        await body(request)
        await asyncio.to_thread(save_app_settings, desktop, toured=True)
        # Sharing what it found waits for that: it may start now.
        workspace.found()
        return {"toured": True}

    @app.post("/api/look/lang")
    async def choose_lang(request: Request):
        # The start screen's choice (start.js): kept before any model is connected.
        payload = await body(request)
        lang = langs.normalize(payload.get("lang"))
        if not lang:
            raise ValueError("invalid_lang")
        await asyncio.to_thread(speak, workspace, lang)
        os.environ["UI_LANG"] = lang
        return {"lang": lang}

    @app.post("/api/look/ui")
    async def choose_ui_lang(request: Request):
        # Settings › Language: the interface's language alone; the character keeps speaking its own.
        lang = langs.normalize((await body(request)).get("lang"))
        if not lang:
            raise ValueError("invalid_lang")
        await asyncio.to_thread(settingsfile.write, workspace.home, {"UI_LANG": lang})
        os.environ["UI_LANG"] = lang
        return {"lang": lang}

    def check() -> dict:
        values = workspace.config()
        key = values.get("LLM_API_KEY", "")
        if not key:
            return {"ok": False, "error": "key_required"}
        try:
            probe = sw.probe_key(values.get("LLM_BASE_URL", ""), key, values.get("LLM_MODEL", ""),
                                 timeout=CHECK_S)
        except Exception:
            return {"ok": False, "error": "model_unreachable"}
        if probe.ok:
            workspace.model_answered()
        # The codes the save gives for the same answers.
        return {"ok": True, "error": ""} if probe.ok else {"ok": False, "error": setupform.probe_error(probe)}

    @app.post("/api/look/check")
    async def check_model(request: Request):
        await body(request)
        values = workspace.config()
        if values.get("LLM_API_KEY"):
            await abilities.load(values.get("LLM_BASE_URL", ""), values["LLM_API_KEY"], values.get("LLM_MODEL", ""))
        return await asyncio.to_thread(check)
