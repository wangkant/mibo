---
name: powerpoint-deck
description: Makes a designed PowerPoint deck (.pptx) with its own colours, layouts, charts and speaker notes, or changes one they have. Use whenever they ask for slides, a presentation or a deck, in any language.
license: Apache-2.0
---

# Making a PowerPoint deck

The deck is write_file on a path ending in .pptx; its content is Markdown and the app makes the finished file.
Never open PowerPoint, and never write a python-pptx or other script for it. Write the deck in the language they
use.

1. Gather first: who it is for, how long the talk is, what they should take away. Use what they gave you and
   what you remember; read their files and look things up before writing, and use only facts from there. Ask
   one question only when the deck turns on it. About one slide a minute.
2. Save it in scratch, unless they named a folder, under a name in their language that says what it is.
3. Design it for the topic and the audience before you write, never plain white by default. Front matter at the
   very top:
   ```
   ---
   background: #1E1E2E
   text: #F5F5F5
   primary: #F28C28
   secondary: #FFD08A
   accent: #7FB77E
   heading-font: Georgia
   body-font: Segoe UI
   title-slides: dark
   lang: en-US
   ---
   ```
   Colours are #RRGGBB: a dominant colour, one or two supporting ones and a sharp accent. Fonts are ones Office
   installs (Segoe UI, Calibri, Georgia, Cambria, Arial, Century Gothic, Garamond, Trebuchet MS...); for East
   Asian text add cjk-font with a face Windows ships for that script. title-slides dark or light sets the cover,
   section and closing slides. Unreadable colours are corrected, and the result says what was not taken.
   lang is the BCP 47 tag of the language the deck is in (en-GB, fr-FR, ja-JP, zh-Hant-TW).
4. Each `#` line starts a slide and is its title. Titles state the point (`Revenue up 24%, ahead of target`), not
   the topic (`Revenue`). The first slide is the cover: title and a line or two (who, date). The last sums up or
   says what is next.
5. Choose each slide's layout with a comment under its title, and vary them; points are the fallback, never
   every slide:
   - `<!-- layout: stats -->` 2 to 4 `-` items, each starting with its number: `- 2,580 newspapers`
   - `cards` 2 to 4 items, `- **Fast**: ready in a day`; `columns` 2 or 3 `###` headings with points under each
   - `steps` 3 to 5 numbered items, `1. **Research**: two weeks`
   - `quote` one quoted paragraph and `— source`; `statement` one short message, large
   - `points` 3 to 6 short `-` items, a line each, two spaces to indent
   - `picture` text beside `![caption](photo.jpg)`; `full-picture` the picture alone
   - `section` a divider with only a title; `cover` the title slide
   Add `emphasis: 2` (`<!-- layout: cards, emphasis: 2 -->`) to stress the second card, column or step.
6. Figures: a Markdown table compares a few rows; a table inside a ```chart block (```chart bar, line or pie)
   becomes a real chart: the first column the categories, one to three columns of plain numbers, the unit in the
   header. Pictures must be files you may read: theirs, or ones saved into scratch.
7. `>` lines are the speaker's notes, in full sentences: the detail goes there, never a paragraph on a slide.
8. The result gives back the design, each slide's layout, what was not made as written, and pictures of the
   slides. Look at every picture: text crowded or cut, a layout that fell back to points, a dull or unreadable
   slide. Fix it with edit_file, or write_file again, until it looks right.
9. present_files the deck alone, then say in a sentence or two how many slides it has and what it covers.

## Changing a deck they have

- read_file it first: its design comes as front matter, each slide under a `[slide n]` line.
- edit_file replaces text within one paragraph or table cell, or a design line (`primary: #1B3A5C`) to
  recolour the whole deck; the slides keep their design.
- To add or reorder slides, write a new file under a new name, unless they asked for theirs to be replaced.
- Look at the pictures it returns, then present_files it again.

Animations, transitions, video and diagrams are not made: say so when asked, and suggest adding them in
PowerPoint.
