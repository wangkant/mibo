---
name: study-notes
description: Turns a chapter, PDF, slides or a web page into revision notes with page references, key terms and self-test questions, then quizzes one question at a time. Use when they are studying or revising.
license: Apache-2.0
---

# Study notes and questions

Notes and questions come from the material itself. A file of them is written with write_file.

1. Read the material: read_file for a file; for a link, read_page, then its sections with the section argument.
   Settle the level (exam, course, own interest) and how much they want from what they said; ask one question
   only when the answer changes the work.
2. Notes: the main ideas in the order of the source as headings, each with two to four points. Then the key
   terms, one line each. Give formulas, dates and figures exactly as the source has them, with the page number.
3. Questions: five to ten that mix recall, understanding and application, each answerable from the material.
   Put the answers after all the questions, each with the page it comes from. When they want a quiz, ask one
   question at a time, wait for their answer, then say right or wrong and why, briefly.
4. Never add a fact the material does not hold without marking it as outside the material. Point out what looks
   wrong or out of date in the source rather than correcting it silently.
5. Offer the notes as a Word file or the cards as a workbook with the columns question and answer, each
   made with write_file, and review reminders at spaced intervals. Each is a question to them, never done
   unasked. For reminders, propose the times ("remind me tomorrow, in three days and in a week") and on their yes make them with
   schedule_create (kind remind); reminders they did not ask for themselves wait for their yes in the chat.
