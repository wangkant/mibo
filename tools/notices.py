"""Write the licence notices a frozen Mibo ships with its program, and check the licences of what it takes in.

    python tools/notices.py <folder>    Mibo's LICENSE and NOTICE, and THIRD_PARTY_NOTICES.txt (mibo/notices.py)
    python tools/notices.py --check     each distribution the freeze takes in under an allowed licence, with its text

The freeze (packaging/windows/mibo.spec) writes them with the interpreter it freezes from: beside mibo.exe on Windows,
in mibo.app's Resources on macOS. As VS Code ships ThirdPartyNotices.txt beside its program (build/gulpfile.vscode.ts)
and Python's Windows installer its LICENSE.txt with the licences of what it bundles.

The check is cargo-deny's licence check as Codex runs it in CI (codex-rs/deny.toml [licenses],
.github/workflows/cargo-deny.yml), for Python distributions; ci.yml and release.yml run it.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import sys
from importlib import metadata
from pathlib import Path

from packaging.licenses import InvalidLicenseExpression, canonicalize_license_expression
from packaging.utils import canonicalize_name

from mibo.notices import FROZEN, THIRD_PARTY, added, bundled, python_licence, texts, third_party

ROOT = Path(__file__).resolve().parents[1]
ADDED = ROOT / "packaging" / "notices"
# Mibo's own files, written beside the program as Python's installer writes LICENSE.txt.
OWN = {"LICENSE": "LICENSE.txt", "NOTICE": "NOTICE.txt"}
WRITTEN = (*OWN.values(), THIRD_PARTY)
# The licences a distribution the freeze takes in may carry: those of Codex's allow list (codex-rs/deny.toml
# [licenses] allow) that Python distributions use, and Python's own family [own choice: PSF-2.0, MIT-CMU, CNRI-Python].
ALLOWED = frozenset({"Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "MIT", "MIT-0", "MPL-2.0", "Unlicense",
                     "CC0-1.0", "PSF-2.0", "MIT-CMU", "CNRI-Python", "0BSD", "Zlib"})
# The licence classifiers (trove-classifiers) that name one of those licences, with its SPDX id: PEP 639's appendix
# lets a tool infer the id of each one-licence classifier but the ambiguous ones it lists ("BSD License", "Apache
# Software License", ...).
CLASSIFIED = {
    "License :: CC0 1.0 Universal (CC0 1.0) Public Domain Dedication": "CC0-1.0",
    "License :: OSI Approved :: CMU License (MIT-CMU)": "MIT-CMU",
    "License :: OSI Approved :: ISC License (ISCL)": "ISC",
    "License :: OSI Approved :: MIT License": "MIT",
    "License :: OSI Approved :: MIT No Attribution License (MIT-0)": "MIT-0",
    "License :: OSI Approved :: Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0",
    "License :: OSI Approved :: Python Software Foundation License": "PSF-2.0",
    "License :: OSI Approved :: The Unlicense (Unlicense)": "Unlicense",
}
# Distributions whose metadata states their licence in no form a tool may read: the licence their own text states,
# read by hand, and the sha256 of that text (of the added one where the wheel has none). cargo-deny's
# [[licenses.clarify]], whose license-files hash makes a changed text fail until it is read again.
CLARIFIED = {
    "clr-loader": ("MIT", "d41c18f66fbc6dccb6a48bde483569a9ca3067636b9f8f33ad64de8ea2ee3f26"),
    "cycler": ("BSD-3-Clause", "f1218143d766da3fea66f13396b7f15df46a83303f29bf96ba6e98eb4d42f408"),
    "kiwisolver": ("BSD-3-Clause", "9ebedced2216050cefa62c4832c13109a54de9aa3ad9bb0ff42fdb878d80443f"),
    "primp": ("MIT", "89a7c32fc5d2071e1969f743b75fb0c23c06aebe7a02d53793bc4ea6d77d9e80"),
    "python-dateutil": ("Apache-2.0 AND BSD-3-Clause", "ba00f51a0d92823b5a1cde27d8b5b9d2321e67ed8da9bc163eff96d5e17e577e"),
    "pywebview": ("BSD-3-Clause", "9c281975c89e3e327b6c141055d0a29950216bd829887ee1e36bf9ab287f2d42"),
}


def write(folder: Path, requirement: str = FROZEN, path: list[str] | None = None, python: Path | None = None,
          notes: Path = ADDED) -> list[str]:
    """Writes the notices into `folder`; the distributions with no licence text found, by name."""
    python = python or python_licence()
    if python is None:
        raise SystemExit("Python's LICENSE.txt is not where its installers put it, and a frozen Mibo carries Python")
    for name, text in texts(bundled(requirement, path)[0]):
        if name in OWN:
            (folder / OWN[name]).write_text(text + "\n", encoding="utf-8")
    text, missing = third_party(requirement, path, python, notes)
    (folder / THIRD_PARTY).write_text(text, encoding="utf-8")
    return missing


def _spdx(text: str) -> str | None:
    try:
        return str(canonicalize_license_expression(text))
    except InvalidLicenseExpression:
        return None


def stated(dist: metadata.Distribution) -> str | None:
    """Its licence as an SPDX expression, from its metadata: License-Expression; else its licence classifiers when
    each names one licence (PEP 639 leaves AND or OR open for several, so each must pass); else License when it is
    an SPDX expression [own choice: the deprecated field read only then]."""
    meta = dist.metadata
    if meta.get("License-Expression"):
        return _spdx(meta["License-Expression"])
    classifiers = [c for c in meta.get_all("Classifier") or []
                   if c.startswith("License :: ") and c != "License :: OSI Approved"]
    if classifiers and all(c in CLASSIFIED for c in classifiers):
        return " AND ".join(dict.fromkeys(CLASSIFIED[c] for c in classifiers))
    return _spdx((meta.get("License") or "").strip())


def met(expression: str) -> bool:
    """Whether allowed licences meet an SPDX expression, as cargo-deny reads one: AND needs both sides, OR either;
    WITH binds before AND and AND before OR (SPDX 2.3 Annex D); a licence with an exception passes only as listed."""
    tokens = re.findall(r"[()]|[^\s()]+", expression)

    def either() -> bool:
        found = both()
        while tokens[:1] == ["OR"]:
            tokens.pop(0)
            found = both() or found
        return found

    def both() -> bool:
        found = one()
        while tokens[:1] == ["AND"]:
            tokens.pop(0)
            found = one() and found
        return found

    def one() -> bool:
        token = tokens.pop(0)
        if token == "(":
            found = either()
            tokens.pop(0)
            return found
        if tokens[:1] == ["WITH"]:
            token = f"{token} WITH {tokens[1]}"
            del tokens[:2]
        return token in ALLOWED

    return either()


def check(requirement: str = FROZEN, path: list[str] | None = None, notes: Path = ADDED) -> list[str]:
    """What keeps each distribution the freeze takes in from shipping, a line each: no licence text, a licence its
    metadata states in no form a tool may read, or one the allowed licences do not meet."""
    found = []
    for dist in sorted(bundled(requirement, path)[1:], key=lambda d: canonicalize_name(d.metadata["Name"])):
        name, label, meta = canonicalize_name(dist.metadata["Name"]), f"{dist.metadata['Name']} {dist.version}", dist.metadata
        own = texts(dist)
        parts = own + added(dist, notes)
        if not parts:
            found.append(f"{label}: no licence text in its distribution; add it as packaging/notices/{name}.txt")
            continue
        digest = hashlib.sha256("\n\n".join(text for _, text in own or parts).encode()).hexdigest()
        expression = stated(dist)
        if expression is None and name in CLARIFIED:
            clarified, read = CLARIFIED[name]
            if digest != read:
                found.append(f"{label}: its licence text changed since it was read as {clarified}; read it again and "
                             f"write its sha256 {digest} in CLARIFIED")
                continue
            expression = clarified
        if expression is None:
            classifiers = [c for c in meta.get_all("Classifier") or [] if c.startswith("License :: ")]
            found.append(f"{label}: its metadata states no licence a tool may read (License-Expression: "
                         f"{meta.get('License-Expression') or 'none'}; classifiers: {classifiers or 'none'}; License: "
                         f"{(meta.get('License') or 'none').strip()[:80]!r}); read its text and add it to CLARIFIED "
                         f"with the sha256 {digest}")
        elif not met(expression):
            found.append(f"{label}: {expression} is not met by the allowed licences")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("folder", type=Path, nargs="?", help="the frozen app's folder the notices go into")
    parser.add_argument("--check", action="store_true", help="check the licences of what the freeze takes in")
    args = parser.parse_args(argv)
    if args.check == bool(args.folder):
        parser.error("give the folder, or --check")
    if args.check:
        found = check()
        for line in found:
            print(line, file=sys.stderr)
        if not found:
            print(f"{len(bundled()) - 1} distributions, each under an allowed licence and with its text")
        return 1 if found else 0
    missing = write(args.folder)
    for name in missing:
        print(f"{name}: no licence text in its distribution; add it as packaging/notices/{name}.txt", file=sys.stderr)
    print(f"{', '.join(WRITTEN)} written in {args.folder}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
