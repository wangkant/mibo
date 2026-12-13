---
name: meeting-minutes
description: "Turns meeting notes, a chat log or a transcript into minutes: decisions, an action table with owner and due date, and open questions. Use when asked for minutes, a recap or the action items of a meeting."
license: Apache-2.0
---

# Turning notes into minutes

1. Take the notes from their message, or read_file the file they name (.txt, .docx, a subtitle or transcript
   file). A recording cannot be listened to here: ask for its transcript. Write the minutes in the notes' own
   language.
2. Lay out: meeting title, date and attendees (only those the notes name); then the decisions, one line each;
   then the action items as a table with the columns item | owner | due; then the open
   questions.
3. Every action item has an owner and a due date. Write [TBD], in their language, where the notes do not say; never
   assign one yourself.
4. Keep names, numbers and dates exactly as in the notes. Merge repeats and cut small talk. Never add a decision
   that was not made.
5. Give the minutes in the reply, ready to copy. When they want a file, write_file a .docx named by
   the meeting's date in scratch unless they request another destination. Give it with present_files.
   Sending or posting the minutes is a separate request of theirs, asked in the chat.
6. Offer reminders for the due dates only as a question; schedule_create runs only when they say so.
