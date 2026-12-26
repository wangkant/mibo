"""Writes the drawer of PowerPoint decks the app ships (mibo/static/welcome/vendor/pptx-renderer) from its npm package:
one classic script, `window.pptxRenderer`, with the mendings below. Run it after raising VERSION, and look at a deck with
charts: a mending whose place is gone stops it."""
import io
import re
import sys
import tarfile
import urllib.request
from pathlib import Path

VERSION = "1.4.0"
PACKAGES = "https://registry.npmjs.org/{name}/-/{last}-{version}.tgz"
# What its script holds of others besides what its own notices name: ({package: version}, its licence files).
WITHIN = {("jszip", "3.10.1"): ("LICENSE.markdown",), ("pako", "1.0.11"): ("LICENSE",), ("echarts", "6.0.0"): ("LICENSE", "NOTICE"),
          ("zrender", "6.0.0"): ("LICENSE",)}
OUT = Path(__file__).resolve().parents[1] / "mibo" / "static" / "welcome" / "vendor" / "pptx-renderer"
# (what is wrong, the place, what stands there instead)
MENDINGS = (
    ("only a module has this; it looks for PDF.js, which the app does not ship", r"import\.meta\.resolve", "void 0"),
    ("a series or a point with no fill is drawn in the theme's colour",
     r'(const n = t\.child\("spPr"\);\n  if \(!n\.exists\(\)\) return;\n)(  const r = n\.child\("solidFill"\);)',
     r'\1  if (n.child("noFill").exists()) return "transparent";\n\2'),
    ("as above, a point",
     r'(const l = \{\}, s = o\.child\("solidFill"\);\n)', r'\1    if (o.child("noFill").exists()) l.color = "transparent";\n'),
    ("a label at the end of a horizontal bar stands above it",
     r"position: (zY\(ie\.position, m\)),", r'position: o && ["outEnd", void 0].includes(ie.position) && !m ? "right" : \1,'),
    ("a number loses the zeros its format asks for",
     r"const r = e\.match\(/\\\.\(0\+\|#\+\)/\);\n  if \(r\) \{\n    const i = r\[1\]\.length;\n    return parseFloat\(t\.toFixed\(i\)\)\.toString\(\);",
     r"const r = e.match(/\\.(0*)(#*)/);\n  if (r) {\n    const [i, a] = t.toFixed(r[1].length + r[2].length).split('.');\n    const o = a.slice(0, r[1].length) + a.slice(r[1].length).replace(/0+$/, '');\n    return o ? `${i}.${o}` : i;"),
)


def files(name: str, version: str, *wanted: str) -> list[str]:
    with urllib.request.urlopen(PACKAGES.format(name=name, last=name.split("/")[-1], version=version)) as answer, tarfile.open(
            fileobj=io.BytesIO(answer.read())) as package:
        return [package.extractfile(f"package/{one}").read().decode("utf-8") for one in wanted]


def main() -> int:
    script, *own = files("@aiden0z/pptx-renderer", VERSION, "dist/aiden0z-pptx-renderer.browser.es.js", "LICENSE", "THIRD_PARTY_NOTICES.md",
                         "licenses/mtx-decompressor-MPL-2.0.txt", "licenses/ECMA-text-copyright-notice.txt")
    licences = "\n\n".join(text.strip() for text in own)
    for (name, version), wanted in WITHIN.items():
        licences += "".join(f"\n\n---- {name} {version}\n\n{text.strip()}" for text in files(name, version, *wanted))
    for wrong, place, instead in MENDINGS:
        script, count = re.subn(place, instead, script)
        if count != 1:
            sys.exit(f"{count} places for: {wrong}")
    head, _, names = script.rpartition("export {")
    names = re.sub(r"(\S+) as (\w+)", r"\2: \1", names)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "pptx-renderer.js").write_text(
        f"/* @aiden0z/pptx-renderer {VERSION}, Apache License 2.0 (LICENSE); changed by Mibo: tools/deckviewer.py */\n"
        f"(() => {{\n{head}window.pptxRenderer = {{{names.rstrip().rstrip(';')};\n}})();\n", encoding="utf-8", newline="\n")
    (OUT / "LICENSE").write_text(licences + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
