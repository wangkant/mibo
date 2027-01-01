"""A file tool's job (panel.Shell.file): made ready and checked before the gate, with absolute paths, so the
error a model can fix comes back at once with no question; then done in Python once the gate let it through."""
from __future__ import annotations

import difflib
import errno
import io
import os
import re
import time
import webbrowser

from mibo.shell import answers, checkpoint, files, loose, office, patch, read, words
from mibo.shell.grants import Grants, held_inside, norm, under
from mibo.shell.office import deck_media
from mibo.shell.paths import names_share, opened
from mibo.shell.run import _junction
from mibo.shell.shares import own_place
from mibo.system.shown import open_path
from mibo.system.spelling import composed, on_disk, one_name, one_path
from mibo.text import i18n

# Items looked at in the granted folders when finding a file the model named badly.
FIND_MOST = 20000
_WEB = re.compile(r"^https?://", re.IGNORECASE)
# What a miss in a notebook adds: it is matched by its cells, as read_file shows them.
NOTEBOOK = (". In a notebook, match a cell's source as read_file shows it under its [cell n: kind] line, without its "
            "outputs")


def _missing(path: str) -> ValueError:
    return ValueError(f"There is no {path}. List the folder with list_files to find its exact name.")


def _found(raw: str, grants: Grants) -> str:
    """The one item in the granted folders named as a badly built path ends ("t27 in budget.xlsx" finds
    t27/budget.xlsx), as coding agents point a missing path to the file that is there; "" for none or several.
    Folder names written before the name pick among several. Nothing outside the granted folders is looked at, nor in one
    inside them that their rules hold."""
    parts = [one_name(w) for w in re.split(r"[\\/\s]+", raw) if w]
    hits: dict[str, str] = {}
    seen = 0
    for root in grants.folders(there=True):
        answers.at(root)
        stack, held = [root], files.Held(held_inside(grants, norm(root)))
        while stack and seen < FIND_MOST:
            try:
                entries = list(os.scandir(stack.pop()))
            except OSError:
                continue
            for entry in entries:
                seen += 1
                if one_name(entry.name) == parts[-1]:
                    hits[norm(entry.path)] = entry.path
                if entry.is_dir(follow_symlinks=False) and not entry.is_symlink() and not _junction(entry.path) and not (
                        held.rows and norm(entry.path) in held.rows):
                    stack.append(entry.path)
    found = list(hits.values())
    if len(found) > 1:
        found = [p for p in found if one_name(os.path.basename(os.path.dirname(p))) in parts[:-1]]
    return found[0] if len(found) == 1 else ""


def _place(raw: str, base: str, grants: Grants, find: bool = False) -> str:
    """A path the model gave, absolute: relative ones from the working folder, ~ and %VARS% opened. With
    `find`, one that is not there is looked for in the granted folders by its name (_found)."""
    text = opened(raw)
    place = own_place(os.path.normpath(os.path.join(base, text)) if text else base)
    if not place.isascii():
        # Listings show a name composed; the disk may hold it decomposed.
        place = on_disk(place, composed)
    return (_found(text, grants) or place) if find and text and not os.path.exists(place) else place


def _globbed(path: str, pattern: str) -> tuple[str, str, bool]:
    """A pattern written as coding agents' Glob takes one ("**/*.docx", "reports/*.xlsx"), as the folder, the name
    pattern and whether everything inside is meant: the folders it names before any wildcard go onto `path`, its
    last part is the pattern for names (the file tools match names alone), and a folder part left over means every
    folder inside. Several patterns with ; or , between them keep their names; a pattern with no slash is as it was."""
    if not re.search(r"[\\/]", pattern):
        return path, pattern, False
    parts = [[seg for seg in re.split(r"[\\/]+", one.strip()) if seg not in ("", ".")]
             for one in re.split(r"[;,]", pattern) if one.strip()]
    parts = [segs for segs in parts if segs]
    if not parts:
        return path, "", False
    names = ";".join(dict.fromkeys(segs[-1] for segs in parts))
    if len({tuple(s.lower() for s in segs[:-1]) for segs in parts}) != 1:
        # Folders that differ: the names, looked for in every folder inside.
        return path, names, True
    folders = parts[0][:-1]
    plain = 0
    while plain < len(folders) and not re.search(r"[*?\[]", folders[plain]):
        plain += 1
    # A drive or a root at its start is kept as one: "C:\\Users\\*.txt" names a folder of its own.
    lead = re.match(r"(?:[A-Za-z]:)?[\\/]", pattern.strip())
    inside = os.path.join(lead.group(0) if lead and plain else "", *folders[:plain]) if plain else ""
    place = os.path.normpath(os.path.join(path, inside)) if inside else path
    return place, names, plain < len(folders) or "**" in names


def _pages(raw, path: str) -> list[int]:
    """The page, slide or sheet numbers read_file's `pages` names ("3", "1-5", "2,4-6"), at most PAGES_MOST; ValueError
    says what to give instead."""
    text = str(raw or "").strip()
    if not text:
        return []
    if os.path.splitext(path)[1].lower() not in (".pdf", *office.KINDS):
        raise ValueError("pages is for PDF, .docx, .pptx and .xlsx files: leave it out for this one.")
    spans = [(int(first), int(last or first)) for first, last in re.findall(r"(\d+)(?:\s*-\s*(\d+))?", text)]
    if not spans or re.sub(r"[\d\s,-]", "", text) or any(first < 1 or last < first for first, last in spans):
        raise ValueError(f"Give pages as numbers from 1 and ranges, such as 3, 1-5 or 2,4-6, not {text!r}.")
    if sum(last - first + 1 for first, last in spans) > files.PAGES_MOST:
        raise ValueError(f"Ask for at most {files.PAGES_MOST} pages at a time, then for the next ones.")
    return sorted({n for first, last in spans for n in range(first, last + 1)})


def _look(op: str, args: dict, base: str, grants: Grants) -> dict:
    """read, list, search or open."""
    raw = str(args.get("path") or "").strip()
    path = raw if op == "open" and _WEB.match(raw) else _place(args.get("path") or "", base, grants, True)
    if op == "read" and not os.path.exists(path) and grants.root_of(norm(path)):
        raise _missing(path)
    pattern, deep = str(args.get("pattern") or ""), False
    if op in ("list", "search"):
        # Before the gate, so the folder judged and listed is the one the pattern names.
        path, pattern, deep = _globbed(path, pattern)
    job = {"op": op, "path": path, "folder": path if op in ("list", "search") else os.path.dirname(path)}
    if op == "search":
        job["text"] = str(args.get("text") or "")
        if not job["text"]:
            raise ValueError("Give the text to look for.")
        job.update(how=str(args.get("match") or "words"), output=str(args.get("output") or "lines"),
                   around=max(0, int(args.get("context") or 0)))
        if job["how"] not in files.MATCHES or job["output"] not in files.OUTPUTS:
            raise ValueError(f"match is one of {', '.join(files.MATCHES)}; output one of {', '.join(files.OUTPUTS)}.")
        # Before the gate, so a pattern the model can fix comes back at once.
        files.matcher(job["text"], job["how"])
    if op in ("list", "search"):
        job.update(pattern=pattern, recursive=bool(args.get("recursive")) or deep,
                   sort=str(args.get("sort") or "name"))
    if op == "read":
        job.update(offset=int(args.get("offset") or 1), limit=int(args.get("limit") or files.READ_LINES),
                   pages=_pages(args.get("pages"), path))
    if op == "open" and not job["path"].lower().startswith("http") and not os.path.exists(path):
        raise _missing(path)
    return job


def _text_change(op: str, path: str, args: dict, near: bool = True) -> tuple[dict, list[str], list[str]]:
    """write_file or edit_file on a text file: the new bytes in the file's own encoding and line ends, with the two
    texts' lines."""
    if op == "write":
        text = str(args.get("content") if args.get("content") is not None else "")
        before, encoding, data = files.read_for_change(path) if os.path.isfile(path) else ("", "utf-8", None)
        after = shown = text.replace("\r\n", "\n").replace("\n", "\r\n") if "\r\n" in before else text
    else:
        text, encoding, data = files.read_for_change(path)
        view = files.cells_view(text) if path.lower().endswith(".ipynb") else None
        before = text if view is None else view
        try:
            shown = files.replaced(before, str(args.get("old_string") or ""), str(args.get("new_string") or ""),
                                   bool(args.get("replace_all")), near)
        except ValueError as e:
            raise ValueError(f"{e}{NOTEBOOK if view is not None else ''}") from None
        if shown == before:
            raise ValueError("old_string and new_string are the same: nothing would change.")
        # A notebook is matched and shown by its cells (files.cells_view), and written back as its JSON.
        after = shown if view is None else files.notebook_changed(text, shown)
    job = {"op": "write", "kind": op, "path": path, "folder": os.path.dirname(path),
           "bytes": encoded(path, after, encoding), "before": data}
    return job, before.splitlines(), shown.splitlines()


def encoded(path: str, after: str, encoding: str) -> bytes:
    """`after` in the file's own encoding (files.written_as); ValueError where it holds a character that encoding does not."""
    written = files.written_as(path, after, encoding)
    try:
        return files.encode(after, written)
    except UnicodeEncodeError as e:
        raise ValueError(f"The new text holds {after[e.start:e.end]!r}, which {os.path.basename(path)}'s encoding "
                         f"({written}) does not hold, so nothing was written: its encoding is never changed this "
                         "way. Leave that character out, or ask them whether to convert the file to UTF-8.") from e


def _picture(raw: str, folder: str, grants: Grants) -> tuple[bytes, str]:
    """A picture a deck names, from the deck's own folder when relative: its bytes, read only when read_file would
    read it with no question (the same judge, read.judge, on the same acts); or why it is left out."""
    if _WEB.match(raw):
        return b"", f"{raw} (pictures are not fetched from the web; save it to a file first)"
    if names_share(raw):
        return b"", f"{raw} (a network share is not looked at from here; copy it to a folder first with move_files)"
    path = _place(raw, folder, grants)
    if not os.path.isfile(path):
        return b"", f"{raw} (there is no {path})"
    job = {"op": "read", "path": path, "folder": os.path.dirname(path)}
    verdict = read.judge(read.Reading(files.call(job), folder, files.acts(job, folder), []), grants)
    if verdict.action == "refuse":
        return b"", f"{raw} ({path} is in a protected place, which is never read)"
    if verdict.action != "run":
        return b"", (f"{raw} ({path} is outside the folders they granted: read_file on it asks them for its folder; "
                     "then write the deck again)")
    if os.path.getsize(path) > deck_media.FILE_MOST:
        return b"", f"{raw} (larger than {deck_media.FILE_MOST >> 20} MB)"
    with open(path, "rb") as f:
        data = f.read()
    problem = deck_media.problem(data)
    return (b"", f"{raw} ({problem})") if problem else (data, "")


def _document(op: str, path: str, ext: str, args: dict, grants: Grants) -> tuple[dict, list[str], list[str]]:
    """write_file or edit_file on a Word, Excel or PowerPoint file (office/): the document made from the model's
    Markdown, or the one there changed by exact replacement inside it; with the two documents' text, from which
    the question's difference is taken."""
    name = os.path.basename(path)
    data = files.document_for_change(path) if op == "edit" or os.path.isfile(path) else None
    left_out: list[str] = []
    if op == "write":
        text = str(args.get("content") or "")
        if not text.strip():
            raise ValueError(f"content is empty: give what {name} holds, written as Markdown.")
        images = {}
        for raw in office.pictures(ext, text):
            image, why = _picture(raw, os.path.dirname(path), grants)
            if why:
                left_out.append(why)
            else:
                images[raw] = image
        made = office.make(ext, text, images)
    else:
        old, new = str(args.get("old_string") or ""), str(args.get("new_string") or "")
        if old == new:
            raise ValueError("old_string and new_string are the same: nothing would change.")
        try:
            made = office.replaced(ext, data, old, new, bool(args.get("replace_all")), name)
        except ValueError:
            # Typed with plain quotes, dashes or spaces where the document has typographic ones (loose.respelled).
            spelled = loose.respelled(files.document_lines(path, data, results=False) or [], old)
            if not spelled:
                raise
            made = office.replaced(ext, data, spelled, loose.styled(new, spelled), bool(args.get("replace_all")), name)
    job = {"op": "write", "kind": op, "path": path, "folder": os.path.dirname(path), "bytes": made,
           "before": data, "document": office.summary(ext, made),
           "not_made": office.not_made(ext, text) if op == "write" else [],
           "notes": office.notes(ext, text) if op == "write" else [], "left_out": left_out,
           "outline": office.outline(ext, text) if op == "write" else "",
           "loses": office.lost(data, made) if op == "write" and data is not None else ""}
    # A file there that is not a readable document is replaced whole; its question shows all of the new text.
    before = (files.document_lines(path, data, results=False) if data is not None else None) or []
    after = files.document_lines(path, made, results=False) or []
    job["unworked"] = ext == ".xlsx" and any(office.UNWORKED in line for line in files.document_lines(path, made) or ())
    return job, before, after


def _write(op: str, args: dict, base: str, grants: Grants, near: bool) -> dict:
    """write or edit, with the question's title and difference when a file there is replaced or changed."""
    path = _place(args.get("path") or "", base, grants, op == "edit")
    name, ext = os.path.basename(path), os.path.splitext(path)[1].lower()
    if os.path.isdir(path):
        raise ValueError(f"{path} is a folder.")
    if ext in office.OLD:
        raise ValueError(f"{ext} is the {office.NAMES[office.OLD[ext]]} format from before 2007, which is not "
                         f"written here. Write {os.path.splitext(name)[0]}{office.OLD[ext]} instead: it opens "
                         "in the same program.")
    if like := office.MACROS.get(ext):
        raise ValueError(f"{name} is a kind of file that holds macros, which is read but not changed here. Ask them to save it as "
                         f"{like} in its program and change that, or write a new {like}.")
    if ext == ".pdf" and op == "write":
        raise ValueError("write_file does not make PDFs. Make the document as a .docx instead: they save it as a PDF with "
                         "Save as PDF, where its card opens beside the chat; or workshop.draw it to a .pdf in run_python.")
    if ext in office.KINDS:
        job, before_lines, after_lines = _document(op, path, ext, args, grants)
    else:
        job, before_lines, after_lines = _text_change(op, path, args, near)
    # What the reviewer reads of it (shell/panel.py): the new text, or its whole difference from the file there.
    job["shown"] = files.diff(before_lines, after_lines, name, most=1 << 30) if job["before"] is not None else \
        "\n".join(after_lines)
    if job["before"] is not None:
        job["card"] = words.each(lambda lang: {"title": words.t("cardEdit" if op == "edit" else "cardReplace", lang,
                                                                name=words.quote(name, lang)), "lines": []})
        job["card"]["diff"] = files.diff(before_lines, after_lines, name)
        job["said"] = words.each(lambda lang: words.t("file.edit.ed", lang, name=words.quote(name, lang)))
    elif ext in office.KINDS:
        job["said"] = words.each(lambda lang: words.t("file.make.ed", lang, name=words.quote(name, lang)))
    return job


def _patch(args: dict, base: str, grants: Grants, near: bool) -> dict:
    """apply_patch: every file's change made ready, each hunk found, before anything is written (patch.applied), as one
    write job of several files (`changes`: path, the new bytes or None for a delete, the bytes there or None, where it
    moves to), with one question, one difference and one undo step."""
    try:
        ops = patch.parse(str(args.get("patch") or ""))
    except patch.PatchError as e:
        raise ValueError(str(e)) from None
    if not ops:
        raise ValueError("The patch changes no file: give at least one Add File, Update File or Delete File.")
    changes, shown, named = [], [], set()
    for op in ops:
        path = _place(op.path, base, grants)
        to = _place(op.move_to, base, grants) if op.move_to else ""
        name, ext = os.path.basename(path), os.path.splitext(path)[1].lower()
        for place in filter(None, (path, to)):
            if one_path(place) in named:
                raise ValueError(f"{place} is named twice in the patch: give each file once, with all its hunks.")
            named.add(one_path(place))
        if ext in (*office.KINDS, *office.OLD, *office.MACROS, ".pdf", ".ipynb") or (
                to and os.path.splitext(to)[1].lower() != ext):
            raise ValueError(f"{name}: apply_patch changes plain text files and keeps their kind; change a Word, Excel, "
                             "PowerPoint, PDF or notebook file with edit_file or write_file.")
        if os.path.isdir(path):
            raise ValueError(f"{path} is a folder.")
        if op.kind != "add" and not os.path.isfile(path):
            raise _missing(path)
        if to and os.path.lexists(to):
            raise ValueError(f"{to} is already there, and nothing is replaced by a move.")
        if op.kind == "delete":
            with open(path, "rb") as f:
                data = f.read()
            text = (files.decode(data) or ("",))[0]
            changes.append({"path": path, "bytes": None, "before": data, "to": ""})
            shown.append((path, text.splitlines(), []))
            continue
        before, encoding, data = files.read_for_change(path) if os.path.isfile(path) else ("", "utf-8", None)
        crlf = "\r\n" in before and before.count("\n") == before.count("\r\n")
        if op.kind == "add":
            after = op.content
        else:
            try:
                after = patch.applied(before.replace("\r\n", "\n"), op.hunks)
            except patch.Miss as e:
                first = next((line.strip() for line in e.pattern if line.strip()), "")
                close = difflib.get_close_matches(first, [line.strip() for line in before.splitlines()], n=2,
                                                  cutoff=0.5) if near and first else []
                raise ValueError(f"{op.path}: {e}" + ("; the nearest lines are: " + " | ".join(close) if close else "")
                                 + ". Nothing was changed.") from None
        after = after.replace("\n", "\r\n") if crlf else after
        changes.append({"path": path, "bytes": encoded(to or path, after, encoding), "before": data, "to": to})
        shown.append((to or path, before.splitlines(), after.splitlines()))
    whole = "\n".join(f"@@ {path} @@\n{files.diff(was, now, os.path.basename(path), most=1 << 30)}" for path, was, now in shown)
    count = len(changes)
    job = {"op": "write", "kind": "patch", "path": changes[0]["to"] or changes[0]["path"],
           "folder": os.path.dirname(changes[0]["path"]), "changes": changes, "before": b"",
           "bytes": b"\0".join(c["bytes"] or b"" for c in changes), "shown": whole}
    job["card"] = words.each(lambda lang: {"title": words.file_doing("patch", {"count": count}, lang, asked=True),
                                           "lines": [words.visible(c["to"] or c["path"]) for c in changes[:10]]})
    job["card"]["diff"] = "\n".join(f"@@ {path} @@\n{files.diff(was, now, os.path.basename(path))}"
                                    for path, was, now in shown)
    job["said"] = words.each(lambda lang: words.file_doing("patch", {"count": count}, lang, done=True))
    return job


def _some(names: list[str]) -> str:
    """The first ten of `names`, and how many more."""
    return ", ".join(names[:10]) + (f" and {len(names) - 10} more" if len(names) > 10 else "")


def _move(args: dict, base: str, grants: Grants) -> dict:
    moves, copy, items = [], bool(args.get("copy")), args.get("moves") or []
    if not items:
        raise ValueError("Give at least one move.")
    # Every item that cannot go is told at once, so that the list is written out again only once.
    missing: list[str] = []
    taken: dict[str, list[str]] = {}
    landed: set[str] = set()
    doubled: dict[str, str] = {}
    for item in items:
        if not isinstance(item, dict) or not item.get("from") or not item.get("to"):
            raise ValueError("Each move needs from and to.")
        src, raw_to = _place(item["from"], base, grants, True), str(item["to"])
        if not os.path.exists(src):
            missing.append(src)
            continue
        dest = _place(raw_to, base, grants)
        into = raw_to.endswith(("\\", "/")) or os.path.isdir(dest)
        target = os.path.join(dest, os.path.basename(src.rstrip("\\/"))) if into else dest
        if os.path.exists(target) and one_path(target) != one_path(src):
            taken.setdefault(os.path.dirname(target), []).append(os.path.basename(target))
            continue
        # Two moves landing on one name: the second would replace the first (shutil.move copies over a file).
        if one_path(target) in landed:
            doubled.setdefault(one_path(target), target)
            continue
        landed.add(one_path(target))
        moves.append({"from": src, "to": target, "folder": dest if into and not os.path.isdir(dest) else (
            "" if os.path.isdir(os.path.dirname(target)) else os.path.dirname(target))})
    why = [*([f"there is no {_some(missing)} (list_files gives the exact names)"] if missing else []),
           *(f"already there in {folder}, and nothing is replaced this way: {_some(names)}"
             for folder, names in taken.items()),
           *([f"more than one would land on {_some(list(doubled.values()))} (to put them into a folder, end `to` with "
              f"{os.sep})"] if doubled else [])]
    if why:
        raise ValueError(f"Nothing was {'copied' if copy else 'moved'}. {len(items) - len(moves)} of {len(items)} cannot "
                         f"go: {'; '.join(why)}. Call again without them, or give them other names.")
    return {"op": "move", "moves": moves, "copy": copy, "folder": os.path.dirname(moves[0]["from"]),
            "told": words.move_told(moves, copy), "said": words.each(lambda lang: words.move_said(moves, copy, lang))}


def _delete(args: dict, base: str, grants: Grants) -> dict:
    paths = [_place(p, base, grants, True) for p in args.get("paths") or [] if str(p).strip()]
    missing = [p for p in paths if not os.path.exists(p)]
    if not paths or missing:
        raise ValueError(f"There is no {missing[0]}." if missing else "Give the paths to delete.")
    def title(lang: str) -> str:
        if len(paths) > 1:
            return words.t("cardBinMany", lang, count=len(paths))
        return words.t("cardBin", lang, name=words.quote(os.path.basename(paths[0].rstrip("\\/")), lang))

    return {"op": "delete", "paths": paths, "folder": os.path.dirname(paths[0]),
            "said": words.each(lambda lang: words.file_doing("delete", {"paths": paths}, lang, done=True)),
            # The question says where they go; the gate's own lines below it say what is in them.
            "card": words.each(lambda lang: {"title": title(lang), "lines": []})}


def away(op: str, args: dict, folder: str, grants: Grants) -> dict | None:
    """The job judged first when a call, or the `folder` it names, is on another computer's share (paths.names_share):
    what it would do, by its text alone, with nothing there looked up; None when it names none."""
    base = opened(folder)
    moves = [m for m in args.get("moves") or [] if isinstance(m, dict)]
    raws = [args.get("path"), *(args.get("paths") or []), *(m.get(k) for m in moves for k in ("from", "to")),
            *(patch.paths(str(args.get("patch") or "")) if op == "patch" else ())]
    places = {raw: os.path.join(base, opened(raw)) for raw in dict.fromkeys(str(r or "") for r in raws)}
    shares = [os.path.normpath(place) for place in (*places.values(), base) if names_share(place)]
    mine = grants.folders() if shares else []
    shares = list(dict.fromkeys(share for share in shares if names_share(share, mine)))
    if not shares:
        return None
    named = patch.paths(str(args.get("patch") or "")) if op == "patch" else []
    path = places[named[0] if named else str(args.get("path") or "")]
    job = {"op": "write" if op in ("edit", "patch") else op, "kind": op, "away": shares, "path": path, "folder": "",
           "text": str(args.get("text") or ""), "paths": [places[str(p or "")] for p in args.get("paths") or []],
           "moves": [{k: places[str(m.get(k) or "")] for k in ("from", "to")} for m in moves],
           "copy": bool(args.get("copy")),
           "card": words.each(lambda lang: {"title": words.away_title(shares, op, {**args, "path": path}, lang),
                                            "lines": []})}
    if op in ("write", "edit", "patch"):
        # What the reviewer reads of it (`_write`): the new text, the change by its two texts, or the patch.
        job["shown"] = str(args.get("content") or "") if op == "write" else str(args.get("patch") or "") if op == "patch" else (
            f"- {args.get('old_string') or ''}\n+ {args.get('new_string') or ''}")
        job["bytes"] = job["shown"].encode("utf-8", "replace")
    return job


def prepare(op: str, args: dict, base: str, grants: Grants, near: bool = True) -> dict:
    """What a file tool will do, with absolute paths from the working folder `base`, checked before the gate;
    ValueError says what the model can fix, with nothing of what a file holds unless `near` (files.replaced)."""
    if op in ("read", "list", "search", "open"):
        return _look(op, args, base, grants)
    if op in ("write", "edit"):
        return _write(op, args, base, grants, near)
    if op == "patch":
        return _patch(args, base, grants, near)
    if op == "move":
        return _move(args, base, grants)
    if op == "delete":
        return _delete(args, base, grants)
    raise ValueError(f"No file tool {op}.")


def _open(path: str, home) -> str:
    if os.environ.get("SHELL_OPEN_DRY"):
        # The measuring script (tools/measure/computer_tasks.py) checks what would open without a window.
        return f"Opened {path} (not shown: SHELL_OPEN_DRY is set)."
    if _WEB.match(path):
        if not webbrowser.open(path):
            raise OSError(errno.ENOEXEC, "no browser on this computer opens it", path)
        return f"Opened {path} in their default browser."
    open_path(path)
    return f"Opened {path} with its default program."


def moved(change: dict) -> bool:
    """A patch's move that leaves the file's text as it was, and so is a rename. One that changes it is written anew there
    and taken away here: a file replaced whole is a new one, which the turn's checkpoint would not know for the one moved."""
    return bool(change["to"]) and change["bytes"] == change["before"]


def _patched(job: dict) -> str:
    """A patch's changes, file by file as it gave them: a move renamed or written anew, a delete to the Recycle Bin.
    The job then holds what went to the bin (`recycled`) and what it cannot take (`unbinned`), as a delete's does."""
    lines, bin_ = [], i18n.bin_name()
    job["recycled"], job["unbinned"] = [], []
    for change in job["changes"]:
        path, to = change["path"], change["to"]
        if change["bytes"] is None:
            if files.recycle([path]):
                job["recycled"].append(path)
                lines.append(f"Moved to the {bin_}: {path}")
            elif files.bin_refuses(path):
                job["unbinned"].append(path)
            else:
                lines.append(f"Not moved to the {bin_}, and still there (in use, or no access): {path}")
            continue
        try:
            if moved(change):
                files.relocate(path, to)
            else:
                os.makedirs(os.path.dirname(to or path), exist_ok=True)
                files.write_whole(to or path, io.BytesIO(change["bytes"]))
            if to and not moved(change):
                os.remove(path)
        except PermissionError as e:
            raise OSError(e.errno, "the file is open in another program or is read-only; ask them to close it there, "
                                   "then apply the patch again (undo takes back what of it was done)", to or path) from e
        done = "Changed" if change["before"] is not None else "Made"
        lines.append(f"Moved {path} to {to}" if moved(change) else f"{done} {to or path}"
                     + (f" (moved from {path})" if to else "") + f" ({files.size(len(change['bytes']))})")
    return "\n".join(lines)


def _write_file(job: dict) -> str:
    if job.get("changes"):
        return _patched(job)
    os.makedirs(os.path.dirname(job["path"]), exist_ok=True)
    try:
        files.write_whole(job["path"], io.BytesIO(job["bytes"]))
    except PermissionError as e:
        # Word, Excel and PowerPoint hold the file they have open.
        raise OSError(e.errno, "the file is open in another program or is read-only; ask them to close it "
                               "there, then write it again", job["path"]) from e
    done = f"{'Changed' if job['before'] is not None else 'Made'} {job['path']} ({files.size(len(job['bytes']))})"
    if job.get("document"):
        told = "".join((
            f" It has no {' and no '.join(job['not_made'])}: those are not made this way." if job["not_made"] else "",
            f" Made otherwise than written: {'; '.join(job['notes'])}." if job["notes"] else "",
            f" Pictures left out: {'; '.join(job['left_out'])}." if job["left_out"] else ""))
        outline = f" {job['outline']}" if job.get("outline") else ""
        if job["unworked"]:
            outline += (" Some of its formulas are worked out only when they open it in Excel; until then the results of those "
                        "are not in the file (read_file marks them).")
        return (f"{done}: {job['document']}.{told}{' Tell them.' if told else ''}{outline} The file is finished and "
                "saved; no program has to be opened to make it. When it is what they asked for, give it to them with "
                "present_files.")
    return done + "."


def _moved(job: dict) -> str:
    """The moves or copies made, each told as it went. The job then holds those made (`moves`), whether any was not
    made whole (`partly`), and the folders whose copy may be their only whole one (`only_copy`)."""
    copy, made, whole, lines, first = job["copy"], [], [], [], None
    for m, failed, short in files.move(job["moves"], copy):
        src, to = m["from"], m["to"]
        if failed is not None:
            first = first or failed
            lines.append(f"Not {'copied' if copy else 'moved, still where it was'}: {src} ({failed.strerror or failed})")
            continue
        made.append(m)
        if not short:
            whole.append(m)
            lines.append(f"{'Copied' if copy else 'Moved'} {src} -> {to}")
        elif copy:
            lines.append(f"Copied {src} -> {to}, but not all of it. Left out: {short}")
        else:
            lines.append(f"Copied whole {src} -> {to}, but {short}")
            if os.path.isdir(to):
                job.setdefault("only_copy", []).append(to)
    if not made:
        raise first
    if len(whole) < len(job["moves"]):
        # The step's line says no more than was done: a move whose original is still there is a copy.
        told, as_copy = (made, True) if copy or not whole else (whole, False)
        job.update(partly=True, moves=made, told=words.move_told(told, as_copy),
                   said=words.each(lambda lang: words.move_said(told, as_copy, lang)))
    return "\n".join(lines)


def perform(job: dict, grants: Grants, home) -> str:
    """Does a judged file tool's work; what came of it, for the model. OSError says what failed."""
    op = job["op"]
    held = files.Held(held_inside(grants, norm(job["path"]))) if op in ("read", "list", "search") else None
    # A folder given to read_file is listed, which is what the model was after, with no round lost: the gate judged
    # a read of what it holds, and a listing takes less.
    if op == "read" and os.path.isdir(job["path"]):
        return files.listing(job["path"], grants.places, found=job.setdefault("found", []), held=held)
    # A file given to list_files is listed alone, as its folder would list it (files.listing), and never read: the
    # gate judged a listing, which takes names alone.
    if op == "read":
        answers.at(job["path"])
        shown = files.picture(job["path"])
        if shown:
            job["pictures"] = [shown[1]]
            return shown[0]
        filmed = files.video(job["path"])
        if filmed:
            job["pictures"] = filmed[1]
            return filmed[0]
        offset, limit = job["offset"], job["limit"]
        if job.get("pages"):
            span = files.page_span(job["path"], job["pages"])
            if isinstance(span, str):
                return span
            offset, limit = span
        out, pictures, job["span"] = files.taken(job["path"], offset, limit)
        if job.get("pages") and job["path"].lower().endswith(".pdf"):
            # Drawn whole, text and all; where pdftoppm is missing the scanned pages drawn by `taken` stand.
            drawn, said = files.page_pictures(job["path"], job["pages"])
            pictures, out = drawn or pictures, out + said
            out += files.PAGES_DRAWN if pictures else "" if said else files.PAGES_UNDRAWN
        if pictures:
            job["pictures"] = pictures
        return out
    # A capped listing or search is kept whole beside the tool results (engine/spill.py), named as they are.
    def spill(text: str) -> str:
        from mibo.engine import spill as kept  # noqa: PLC0415 up
        return kept.save(home, text, job.get("kept_as") or op)
    if op == "list":
        return files.listing(job["path"], grants.places, job["pattern"], job["recursive"], job["sort"],
                             job.setdefault("found", []), held, spill)
    if op == "search":
        found, took = job.setdefault("found", []), job.setdefault("took", [])
        ways = {"how": job["how"], "output": job["output"], "around": job["around"], "spill": spill}
        if os.path.isfile(job["path"]):
            # A file given to search_files: that file alone is searched, in its folder.
            return files.search(os.path.dirname(job["path"]), job["text"], grants.places, "",
                                os.path.basename(job["path"]), found, took, **ways)
        return files.search(job["path"], job["text"], grants.places, job["pattern"], found=found, took=took, held=held,
                            **ways)
    if op == "open":
        return _open(job["path"], home)
    if op == "write":
        return _write_file(job)
    if op == "move":
        return _moved(job)
    if op == "delete":
        started, bin_ = time.time(), i18n.bin_name()
        if files.recycle(job["paths"]):
            job["recycled"] = list(job["paths"])
            return f"Moved to the {bin_}: " + ", ".join(job["paths"])
        # What the bin cannot take (no bin on its volume, or larger than the bin holds) is left where it was
        # (files.recycle) and the person is asked about it next (shell/panel.py `_past_bin`). What was not moved for
        # another reason (in use, no access) stays with no question, as Windows asks only about the first; what is
        # gone and not in the bin is said so.
        left = [p for p in job["paths"] if os.path.lexists(p)]
        job["unbinned"] = [p for p in left if files.bin_refuses(p)]
        gone = [p for p in job["paths"] if p not in left]
        job["recycled"] = [p for p in gone if checkpoint.in_bin(p, started)]
        # What went with its folder is in the bin inside it.
        lost = [p for p in gone if p not in job["recycled"] and not any(
            p != r and under(norm(p), norm(r)) for r in job["recycled"])]
        stuck = [p for p in left if p not in job["unbinned"]]
        return "\n".join(line for line in (
            f"Moved to the {bin_}: {', '.join(job['recycled'])}" if job["recycled"] else "",
            f"Deleted for good by the system, not moved to the {bin_}: {', '.join(lost)}" if lost else "",
            f"Not moved: the {bin_} cannot take {', '.join(job['unbinned'])}." if job["unbinned"] else "",
            f"Not moved, and still there (in use, or no access): {', '.join(stuck)}" if stuck else "") if line)
    raise ValueError(op)
