# Character packs

Mibo is the one character the app comes with. Every other character is a pack: a folder of plain files that a person adds.

| Pack | To add it, write to Mibo |
|---|---|
| [White Dragon](bailong) (白龙) | Add the character pack White Dragon. |
| [Big Fish](dafeiyu) (大肥鱼) | Add the character pack Big Fish. |
| [Milady](daxiaojie) (大小姐) | Add the character pack Milady. |

Settings › Character › More characters adds them with a press too. Their pictures are under
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/), with the credit in the `LICENSE.md` of each folder.
The picture `characters.webp` in `docs/readme/` shows the three beside Mibo, under the same
licence.

To make a character of your own, use the [character design kit](../../docs/character-kit).

## The format

A pack is a folder, or a ZIP archive of one, with these files. Its name is the folder's name.

| File | |
|---|---|
| `CHARACTER.md` | Required. The front matter names the character; the text under it is what the model is told, up to 16,000 characters. |
| `CHARACTER.zh.md` and so on | The same in another language of the app: `de`, `en`, `es`, `fr`, `ja`, `ko`, `pt-BR`, `ru`, `zh`, `zh-TW`. |
| `figure.png` | The whole figure, on a transparent ground or one flat colour. PNG, WebP or JPG. Without it Mibo's figure is shown. |
| `face.png` | The face, square. Without it the app cuts it from the figure. |
| `pet.webp`, `pet.json` | The poses of the desktop pet, as `tools/figure_sheet.py` packs them. Without them the pet is the figure, moved as a whole. |
| `model.vrm` | A 3D model for the desktop pet, VRM 0.x or 1.0, up to 64 MB. |
| `LICENSE.md` | The licence in full. |

```
---
name: wick                 # lowercase letters, digits and hyphens
title: Wick                # the name people see
description: One line about what it is like
license: Apache-2.0
author: Who made it
source: https://…          # where it is from; kept with the pack, never opened by the app
color: "#c98a2c"           # the tint behind its face
---

You are …
```

A pack is data. The app draws every picture again, checks the poses and the model against their formats, and keeps no other
file. Nothing in a pack runs or is downloaded, and the model reads its text alone, which the person sees before the pack is
added.

## A pack in this repository

Put the folder here, add its name to `ORDER` in `tools/character_pack.py`, then run

```
python tools/character_pack.py check data/characters/<name>
python tools/character_pack.py list
```

The names of the packs here are reserved: a pack from elsewhere cannot use them. `packs.json` holds the SHA-256 of every
file. An app checks a download against its own copy, so a released pack changes only with the app.
