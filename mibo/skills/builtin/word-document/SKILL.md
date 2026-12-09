---
name: word-document
description: Writes a Word document (.docx) to hand in, send or print, such as a report, plan, notice or letter, designed for its reader, or changes one they have. Use whenever they ask for a document or for Word, in any language.
license: Apache-2.0
---

# Writing a Word document

The document is write_file on a path ending in .docx; its content is Markdown and the app makes the finished
file with Word's own heading and list styles and page numbers. Never open Word, and never write a python-docx or
other script for it. Write it in the language they use, following that place's conventions for the kind of paper.

1. Gather first: what it is for, who reads it, how long it should be. Use what they gave you and what you
   remember; read their files and look things up before writing, and use only facts from there. Ask one question
   only when the document turns on it.
2. Save it in scratch, unless they named a folder, under a name in their language that says what it is.
3. Design it for the reader, in front matter at the very top:
   ```
   ---
   primary: #1F4E79
   accent: #C55A11
   heading-font: Cambria
   body-font: Calibri
   line-spacing: 1.15
   cover: yes
   lang: en-US
   ---
   ```
   primary colours the title, headings and the table header's tint; accent the title's rule and a quote's bar;
   text the body's ink. Fonts are ones Office installs (Calibri, Cambria, Georgia, Times New Roman, Arial,
   Segoe UI, Garamond...); for East Asian text add cjk-font and cjk-heading-font with faces Windows ships for
   that script. line-spacing 1.0 to 2.0. cover: yes puts the title and the plain lines under it alone on the
   first page. Formal papers (an official letter, an application, a notice) keep to black text and the plain
   faces their convention expects; a report, plan or brochure may carry the organisation's colour. Colours too
   light to read are darkened, and the result says what was not taken.
   lang is the BCP 47 tag of its language (en-GB, fr-FR, ja-JP, zh-Hant-TW); paper (letter, legal, a3, a4)
   only when the reader's differs from their region's.
4. Lay it out:
   - One `#` line is the title; `##` lines are sections, `###` parts within them. Section numbers, where the
     convention uses them, go in the heading's text (`## 1. Overview`).
   - Each paragraph on its own line, one point each.
   - `-` items for things of a kind, `1.` items for steps or a ranking; two spaces to nest.
   - A table whenever figures or options are compared: a header row, one row each, the unit in the header
     (`Amount (USD)`), plain numbers.
   - `>` a note or a quotation, ``` text to be copied exactly, **bold** for the few words a reader must not
     miss, [words](https://...) a link, `\newpage` alone on a line for a new page.
5. Write it whole: every section with its real content, facts and numbers from them or from what you read, none
   made up. A field only they can fill is marked plainly as a blank to fill, such as `[To fill: phone number]`
   in their language. Keep to the length asked; when it runs long, cut words rather than parts.
6. The result gives back what was not made as written and pictures of the pages. Look at every picture: a
   heading alone at a page's foot, a table too wide, a cover that is not alone, colours that clash. Fix it with
   edit_file, or write_file again, until it looks right.
7. present_files the document alone, then say in a sentence or two what it holds.

## Changing a document they have

- read_file it first. edit_file replaces text within one paragraph or one table cell, exactly as read_file shows
  it (no line numbers); the paragraph keeps its style and the words around the change keep their look.
- To add a paragraph after one, give that paragraph as old_string and the same paragraph, a new line and the new
  one as new_string: the new one takes the same style.
- A table row is shown as `| a | b |`; change one cell at a time.
- To rewrite most of it, write a new file under a new name, unless they asked for theirs to be replaced.
- Look at the pages it returns, then present_files it again.

Pictures, charts, footnotes, comments, tracked changes and a table of contents are not made: say so when asked,
and suggest adding them in Word.
