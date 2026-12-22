---
name: translate-document
description: Translates a whole file (Word, PowerPoint, Excel, PDF or text) into another language as a new file, keeping its layout where the format allows, with a list of key terms. Not for a passage in the chat.
license: Apache-2.0
---

# Translating a document

1. Settle the target language and the file, then read_file it. Use folder="scratch" for the translation
   unless they request another destination. Give the source's full path when copying into scratch.
2. Word, PDF and text: write_file a new file of the same kind, with the language in the
   name (`contract (English).docx`); a PDF becomes .docx. Keep the structure: headings as headings, lists as lists,
   tables cell by cell. Numbers, dates, codes, names and links stay as they are.
3. PowerPoint: write_file a new .pptx from what read_file gave: the design lines at the top as they are, one slide
   per `[slide n]`, and under each slide its speaker notes (the lines beginning with >), translated, still
   beginning with >.
4. Excel: never rewrite a workbook. Copy it with
   move_files (copy true) under the new name, then change each text cell of the copy with edit_file; numbers and
   formulas are left alone. A word repeated in many cells takes one edit_file with replace_all.
5. Say plainly what a new file does not carry over: pictures, charts and the exact layout, and in a Word file the
   fonts and colours too (a PowerPoint file keeps those its design lines name). When the exact look matters and the document is short, copy it as
   in step 4 and translate the copy paragraph by paragraph with edit_file. A change may be asked in the chat with
   its difference, so say first how many changes that will be.
6. Translate meaning, not word for word, with terms kept consistent. Give a short list of key terms
   (source → translation) in the reply. Mark anything unclear in the source as [?].
7. Keep the original intact. Check the translation and use present_files to show it in chat.
