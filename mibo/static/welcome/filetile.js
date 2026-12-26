"use strict";
// The sign of a file's kind on a row's tile, told by its name: slides, a text, a sheet, a PDF, code, an archive, sound,
// moving pictures, a picture; any other as a plain file. The colours are the ones people know the office kinds by.
window.paFileTile = (() => {
  const { el, svg, I, files: { extOf, TEXT_KINDS } } = window.paKit;
  const SIGNS = {
    slides: '<path d="M2 3h20"/><path d="M21 3v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V3"/><path d="m7 21 5-5 5 5"/>',
    sheet: '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M3 15h18M9 3v18"/>',
    text: '<path d="M4 6h16M4 12h16M4 18h9"/>',
    code: '<path d="m16 18 6-6-6-6"/><path d="m8 6-6 6 6 6"/>',
    archive: '<rect x="2" y="3" width="20" height="5" rx="1"/><path d="M4 8v11a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8"/><path d="M10 12h4"/>',
    sound: '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
    video: '<rect x="2" y="4" width="20" height="16" rx="4"/><path d="m10 9 5 3-5 3z"/>',
    picture: '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-3.1-3.1a2 2 0 0 0-2.8 0L6 21"/>',
  };
  const KINDS = {
    slides: "pptx ppt pptm potx key odp",
    sheet: "xlsx xls xlsm csv tsv ods numbers",
    text: "docx doc docm dotx odt rtf pages txt text md markdown rst epub",
    pdf: "pdf",
    archive: "zip 7z rar tar gz tgz bz2 xz",
    sound: "mp3 wav m4a flac ogg opus aac",
    video: "mp4 mov webm mkv avi m4v",
    picture: "png jpg jpeg jfif webp gif svg bmp tif tiff heic avif ico psd",
  };
  const KIND_OF = new Map(Object.entries(KINDS).flatMap(([kind, exts]) => exts.split(" ").map((ext) => [ext, kind])));

  const kindOf = (name) => KIND_OF.get(extOf(name)) || (TEXT_KINDS.has(extOf(name)) ? "code" : "");
  // The tile of the file `name`; `icon` where its name tells no kind.
  return (name, icon = I.file) => {
    const kind = kindOf(name);
    const tile = el("span", `out-tile ${kind && `kind-${kind}`}`.trim(), kind === "pdf" ? "PDF" : "");
    tile.setAttribute("aria-hidden", "true");
    if (kind !== "pdf") tile.append(svg(SIGNS[kind] || icon));
    return tile;
  };
})();
