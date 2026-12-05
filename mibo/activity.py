"""What the person is doing at the computer, read on this machine only.

`sense` reads the program in front, how long since the last key or mouse
input, and whether that window fills the screen; `classify` turns the program
into one kind of activity by a catalogue of program identities. The program's
name is used here and dropped: only the kind leaves this module, and it is
never written to disk. A window's title is read only to tell which program a
hosted window is; what a window or a page holds is not read.

Windows reads them through user32 and counts any open microphone or camera as
a call (the capability consent store Windows keeps for both); macOS reads the
frontmost application's name from `lsappinfo` and the idle time from `ioreg`,
neither of which asks for any permission. Full screen is what quiet mode sees.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from typing import NamedTuple


class Sample(NamedTuple):
    activity: str
    idle_s: float
    fullscreen: bool


def _norm(name: str) -> str:
    name = name.strip().casefold()
    for end in (".exe", ".app", ".bin"):
        name = name.removesuffix(end)
    return name


# ---- programs, by what they are for. Windows process names without .exe, and
# macOS application names, lower case.
_PROGRAMS = {
    "browser": ("chrome", "google chrome", "msedge", "microsoft edge", "firefox", "brave", "brave browser",
                "opera", "vivaldi", "arc", "safari", "chromium", "360se", "360chrome", "qqbrowser",
                "sogouexplorer", "2345explorer", "liebao", "whale", "naver whale", "quark", "ucbrowser",
                "yandex", "browser", "yandex browser", "thorium", "floorp", "waterfox", "librewolf", "zen", "duckduckgo", "maxthon",
                "iexplore", "orion"),
    "meeting": ("zoom", "zoom.us", "wemeetapp", "tencentmeeting", "腾讯会议", "voovmeeting", "webex",
                "ciscowebexstart", "cisco webex meetings", "facetime", "gotomeeting", "classin", "around"),
    # Chat programs that also hold calls: a call holds the microphone or the camera open (_call_on).
    "chat": ("wechat", "weixin", "微信", "qq", "tim", "discord", "slack", "telegram", "whatsapp", "line",
             "kakaotalk", "signal", "dingtalk", "钉钉", "feishu", "飞书", "lark", "messenger", "element",
             "wxwork", "企业微信", "skype", "viber", "teams", "ms-teams", "microsoft teams",
             "microsoft teams (work or school)", "messages", "信息", "zalo", "threema", "wire", "mattermost"),
    "coding": ("code", "visual studio code", "code - insiders", "cursor", "windsurf", "trae", "kiro", "devenv",
               "idea64", "idea", "intellij idea", "pycharm64", "pycharm", "webstorm64", "webstorm", "clion64",
               "clion", "goland64", "goland", "rider64", "rider", "phpstorm64", "rubymine64", "datagrip64",
               "studio64", "android studio", "xcode", "sublime_text", "sublime text", "notepad++", "vim",
               "gvim", "nvim", "nvim-qt", "emacs", "zed", "eclipse", "rstudio", "spyder", "matlab",
               "windowsterminal", "wt", "cmd", "powershell", "pwsh", "terminal", "iterm2", "warp",
               "alacritty", "wezterm-gui", "wezterm", "kitty", "hyper", "tabby", "mintty", "putty", "xshell",
               "mobaxterm", "positron", "jupyterlab", "githubdesktop", "github desktop", "sourcetree", "fork",
               "gitkraken", "postman", "dbeaver", "navicat", "hbuilderx", "wechatdevtools", "arduino ide",
               "unity", "unity hub", "godot"),
    "writing": ("winword", "microsoft word", "word", "pages", "obsidian", "notion", "typora", "scrivener",
                "ulysses", "bear", "onenote", "microsoft onenote", "evernote", "印象笔记", "yinxiang", "logseq",
                "joplin", "notepad", "textedit", "文本编辑", "wordpad", "marktext", "ia writer", "craft",
                "yuque", "语雀", "youdaonote", "有道云笔记", "siyuan", "思源笔记", "lyx", "texstudio",
                "texworks", "texmaker", "notes", "备忘录", "メモ", "메모"),
    # Office suites with one window for every kind of file.
    "office": ("wps", "soffice", "libreoffice", "wps office"),
    "spreadsheet": ("excel", "microsoft excel", "et", "numbers"),
    "slides": ("powerpnt", "microsoft powerpoint", "powerpoint", "wpp", "keynote"),
    "studying": ("anki", "quizlet", "eudic", "youdaodict", "goldendict", "百词斩", "扇贝单词"),
    "reading": ("acrobat", "acrord32", "adobe acrobat", "adobe acrobat reader", "foxitpdfreader",
                "foxit pdf reader", "foxitphantom", "foxitpdfeditor", "sumatrapdf", "preview", "预览",
                "プレビュー", "미리보기", "kindle", "calibre", "ebook-viewer", "zotero", "mendeley", "readest",
                "okular", "evince", "skim", "pdfxedit", "pdf-xchange editor", "books", "图书", "ブック",
                "neeview", "koodo reader", "weread", "微信读书", "drawboard pdf", "xodo", "pdfgear",
                "pdfelement"),
    "video": ("vlc", "potplayermini64", "potplayermini", "potplayer", "mpc-hc64", "mpc-hc", "mpc-be64", "mpv",
              "iina", "quicktime player", "tv", "netflix", "bilibili", "哔哩哔哩", "qqlive", "腾讯视频",
              "iqiyi", "爱奇艺", "youku", "优酷", "mgtv", "芒果tv", "kmplayer", "kmplayer64x", "gom", "infuse",
              "plex", "kodi", "wmplayer", "video.ui"),
    "music": ("spotify", "music", "apple music", "音乐", "ミュージック", "음악", "itunes", "cloudmusic",
              "网易云音乐", "neteasemusic", "qqmusic", "qq音乐", "kugou", "酷狗音乐", "kuwomusic", "kwmusic",
              "酷我音乐", "foobar2000", "aimp", "musicbee", "tidal", "deezer", "amazon music", "melon",
              "lx-music-desktop", "yandex music"),
    "gaming": ("steam", "steamwebhelper", "epicgameslauncher", "battle.net", "wegame", "riotclientux",
               "leagueclientux", "league of legends", "valorant-win64-shipping", "genshinimpact", "yuanshen",
               "starrail", "zenlesszonezero", "cs2", "csgo", "dota2", "overwatch", "robloxplayerbeta", "roblox",
               "minecraft", "minecraftlauncher", "minecraft.windows", "eldenring", "wow", "hearthstone",
               "ffxiv_dx11", "gta5", "rocketleague", "r5apex", "tslgame", "osu!", "terraria", "stardew valley",
               "hollow_knight", "bluearchive", "narakabladepoint", "lostark", "maplestory"),
    "designing": ("photoshop", "adobe photoshop", "illustrator", "adobe illustrator", "figma", "sketch",
                  "affinity designer", "affinity photo", "affinity publisher", "designer", "inkscape", "krita",
                  "clipstudiopaint", "clip studio paint", "blender", "coreldrw", "indesign", "adobe indesign",
                  "lightroom", "adobe lightroom", "lightroom classic", "adobe premiere pro", "premiere pro",
                  "afterfx", "adobe after effects", "resolve", "davinci resolve", "final cut pro", "capcut",
                  "jianyingpro", "剪映", "canva", "sai", "sai2", "paintdotnet", "paint.net", "xd", "adobe xd",
                  "framer", "pixso", "mastergo", "aseprite", "cinema 4d", "3dsmax", "maya", "zbrush", "acad",
                  "autocad", "sketchup", "fusion360", "sldworks", "rhino", "lunacy", "mspaint", "paint"),
    # The desktop, the taskbar, the lock screen: nothing to say about them.
    "shell": ("explorer", "finder", "访达", "searchhost", "searchapp", "startmenuexperiencehost",
              "shellexperiencehost", "lockapp", "taskmgr", "systemsettings", "loginwindow", "dock",
              "systemuiserver", "controlcenter", "screensaverengine"),
}
PROGRAMS = {name: kind for kind, names in _PROGRAMS.items() for name in names}

# Unreal games are named <game>-Win64-Shipping.
_GAME_NAME = re.compile(r"-win64-shipping$|-wingdk-shipping$")
# What a kind of program is said to be doing, where the kind is not the doing itself: an office suite holds
# documents, sheets and slides alike, and is said to be writing; slides are studying [own choice].
_DOING = {"browser": "browsing", "office": "writing", "slides": "studying", "chat": "chatting", "shell": "none"}


def classify(program: str, title: str) -> str:
    """The kind of activity a window shows, by the program's identity alone, as Screen Time and RescueTime file
    apps by category (and macOS by the app's LSApplicationCategoryType): writing, coding, reading, studying,
    video, music, gaming, chatting, meeting, designing, spreadsheet, browsing or none. A title says which
    program a hosted window is (a Store app's frame, Minecraft's Java) and nothing more: what a window or a page
    holds is not read, so a page in a browser is browsing."""
    name = _norm(program)
    kind = PROGRAMS.get(name)
    if kind is None and name == "applicationframehost":
        # A Store app's window belongs to its frame host; its title is the app's name.
        kind = PROGRAMS.get(_norm(title.rsplit(" - ", 1)[-1]))
    if kind is None and (_GAME_NAME.search(name) or (name in ("java", "javaw") and "minecraft" in title.casefold())):
        kind = "gaming"
    return _DOING.get(kind, kind) or "none"


# Names a person may type for a program that runs under another name.
_SAME = (("wechat", "weixin", "微信"), ("teams", "msteams", "microsoftteams"), ("vscode", "code", "visualstudiocode"),
         ("word", "winword", "microsoftword"), ("excel", "microsoftexcel"),
         ("powerpoint", "powerpnt", "microsoftpowerpoint"), ("edge", "msedge", "microsoftedge"),
         ("chrome", "googlechrome"), ("tencentmeeting", "wemeetapp", "腾讯会议"), ("feishu", "飞书", "lark"),
         ("dingtalk", "钉钉"), ("wecom", "wxwork", "企业微信"), ("neteasemusic", "cloudmusic", "网易云音乐"),
         ("qqmusic", "qq音乐"), ("yandex", "browser", "yandexbrowser"))


def _bare(name: str) -> str:
    return re.sub(r"[\s_-]", "", _norm(name))


def _ignored(program: str, ignore) -> bool:
    bare = _bare(program)
    names = {bare, *next((group for group in _SAME if bare in group), ())}
    return any(_bare(entry) in names for entry in ignore)


# ---- Windows

_CONSENT = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore"
# The capabilities a call holds open, as Windows' privacy indicator in the taskbar reads them from the same store.
_CALL = ("microphone", "webcam")
# Whether some program has the microphone or the camera open, as the watcher last read it.
_call = {"on": False, "watched": False}


def _watch_call() -> None:
    """On a thread of its own: read the microphone and the camera again each time Windows writes below the
    consent store that a program started or stopped using a capability, and sleep in between
    (RegNotifyChangeKeyValue blocks until then)."""
    import ctypes
    import winreg

    advapi32 = ctypes.WinDLL("advapi32")
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _CONSENT) as key:
        while True:
            _call["on"] = _call_on()
            # A key added (a program's first use) or a value written, anywhere below the store.
            advapi32.RegNotifyChangeKeyValue(ctypes.c_void_p(key.handle), True, 0x1 | 0x4, None, False)


def _call_on() -> bool:
    """Some program has the microphone or the camera open now: a call, whatever its window says.
    Windows keeps when each program last started and stopped using one; a stop of 0 is still on."""
    import winreg

    def in_use(path: str) -> bool:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as app:
                return bool(winreg.QueryValueEx(app, "LastUsedTimeStart")[0]) and \
                    not winreg.QueryValueEx(app, "LastUsedTimeStop")[0]
        except OSError:
            # Never used by this program, or its entry went between the listing and now.
            return False

    def on(path: str) -> bool:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                subs = [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
        except OSError:
            # No program has used this capability here yet.
            return False
        # Each entry opened by its own path: the listing's key is closed once the list is read.
        return any((on if sub == "NonPackaged" else in_use)(path + "\\" + sub) for sub in subs)

    return any(on(_CONSENT + "\\" + name) for name in _CALL)


def _windows_idle() -> float:
    import ctypes
    from ctypes import wintypes

    from . import quiet

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    last = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    quiet._user32.GetLastInputInfo(ctypes.byref(last))
    return ((quiet._kernel32.GetTickCount() - last.dwTime) & 0xFFFFFFFF) / 1000


def _windows(ignore) -> Sample:
    """The window in front as quiet's hook last saw it (it looks each time the
    front changes), the microphone and the camera as their watcher last read them, and the idle
    time: the one thing read here."""
    import threading

    from . import quiet

    if not _call["watched"]:
        _call["watched"] = True
        threading.Thread(target=_watch_call, name="mibo-call", daemon=True).start()

    idle = _windows_idle()
    seen = quiet.front()
    if not seen["hwnd"] or seen["pid"] == os.getpid():
        # Nothing in front, or the app's own window or the pet.
        return Sample("none", idle, False)
    program = seen["path"].replace("\\", "/").rsplit("/", 1)[-1]
    if not program or _ignored(program, ignore):
        return Sample("none", idle, False)
    if _call["on"]:
        return Sample("meeting", idle, False)
    kind = classify(program, seen["title"])
    # A game, a slide show or a window that fills its screen, as quiet mode tells them.
    return Sample(kind, idle, kind != "none" and seen["signal"] != "")


# ---- macOS

def _run(*command: str) -> str:
    return subprocess.run(command, capture_output=True, text=True, timeout=10, check=False).stdout


def _mac_idle() -> float:
    found = re.search(r'"HIDIdleTime" = (\d+)', _run("ioreg", "-r", "-c", "IOHIDSystem", "-d", "1"))
    return int(found[1]) / 1e9 if found else 0.0


def _mac(ignore) -> Sample:
    from . import quiet

    idle = _mac_idle()
    info = _run("lsappinfo", "info", _run("lsappinfo", "front").strip())
    name, pid = re.search(r'^"(.*?)" ASN:', info, re.MULTILINE), re.search(r"\bpid = (\d+)", info)
    if not name or (pid and int(pid[1]) == os.getpid()) or _ignored(name[1], ignore):
        return Sample("none", idle, False)
    kind = classify(name[1], "")
    return Sample(kind, idle, kind != "none" and quiet.sense()[0] != "")


def idle() -> float:
    """Seconds since the last key or mouse input, and nothing else."""
    if sys.platform == "win32":
        return _windows_idle()
    if sys.platform == "darwin":
        return _mac_idle()
    return 0.0


def sense(ignore=()) -> Sample:
    """What is in front now; programs named in `ignore` are not looked at."""
    if sys.platform == "win32":
        return _windows(ignore)
    if sys.platform == "darwin":
        return _mac(ignore)
    return Sample("none", 0.0, False)
