# Character design kit

Everything needed to make a character for Mibo. You describe it, any chat model writes its text, any image model draws it,
and you put both into one folder. No part of this needs the app.

1. Copy the three [prompts](prompts) in your language. The first gives you the text, the second the picture, the third is
   optional.
2. Copy the folder [`template/my-character`](template/my-character) and rename it. Replace `CHARACTER.md` with the text, and
   put the picture beside it as `figure.png`.
3. Compress the folder as a ZIP archive.
4. Add it: Settings › Character › More characters › Add from a file. The app shows the character first and says plainly what
   does not fit.

To share it, put the folder into a repository on GitHub, GitLab, Codeberg or Gitee. Anyone can then paste one sentence into
Mibo:

> Add the character pack at https://github.com/you/your-character

## Where a character is seen

| Where | What | Size on the screen |
|---|---|---|
| Beside its messages, in menus | the face, in a circle | 28 to 40 pixels |
| The start of a chat, Settings | the whole figure | 90 to 160 pixels tall |
| On the bar at the top of the screen while it works in the browser or a program | the face, in a circle | 24 pixels |
| On the desktop, if the pet is on | the whole figure, moving | 190 pixels tall |

At these sizes only a clear outline, a large head and few colours are recognized. Fine lines and small text disappear.

## The text

`CHARACTER.md` starts with a few named lines between two `---`, followed by the text the model is told.

| Line | |
|---|---|
| `name` | The folder's name: lowercase letters, digits and hyphens. |
| `title` | The name people see, up to 64 characters. |
| `description` | What it is like, one line, up to 200 characters. |
| `license`, `author` | What others may do with it, and who made it. Shown to everyone who adds it. |
| `source` | Optional: the address it is from, kept with the pack. |
| `color` | Optional: the tint behind its face, such as `"#c98a2c"`. |

The text speaks to the character as “you”: who it is in one or two sentences, then five to eight short lines on how it talks
and acts. Up to 16,000 characters are taken; about 1,000 are best, because the model reads all of it with every message. It
decides the manner only: what Mibo can do, and what it asks before doing, stays the same with every character.

For another language, put a translation beside it as `CHARACTER.zh.md`, with `title` and `description` in that language.

## The pictures

| File | Needed | Form |
|---|---|---|
| `figure.png` | yes | The whole figure from head to feet, standing, facing the viewer. Upright format, for example 1024 × 1536. |
| `face.png` | no | The head alone, square, at least 256 × 256. Without it the app takes the upper half of the figure. |
| `pet.webp`, `pet.json` | no | Poses for the desktop pet, for those who draw: see [the format](../../data/characters/README.md). |
| `model.vrm` | no | A 3D model for the desktop pet, VRM 0.x or 1.0, up to 64 MB. |

- **Ground.** Transparent is best. One flat colour works too: the app cuts away what is round the figure, but not a gap
  enclosed by it, such as between an arm and the body.
- **Margins.** Any. The app trims the picture and stands the figure on its feet.
- **Size.** At least 200 pixels tall, 1,000 or more is best; at most 4,096 pixels a side. PNG, WebP or JPG.
- **Proportions.** The head is about two fifths of the height, so that the face can be cut from the figure.
- A pack may be 80 MB in all.

## Whose character it is

Make your own. A living person, or a character that belongs to someone else, needs their permission, and a pack shows its
author and licence to everyone who adds it.

## An example

[`example/wick`](example/wick) is a finished pack made with this kit: Wick, a storm lantern. Its text is the answer to the
first prompt for the wish “an old storm lantern, calm and brief”; its picture is drawn by hand in
[`figure.svg`](example/figure.svg). It has a `face.png` of its own, because its glass head is larger than half of it. Both
are under this repository's licence.

In a clone of this repository, `python tools/character_pack.py check <folder>` says what does not fit.
