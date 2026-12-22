# Renaming many files to one pattern

Names change, contents never.

1. Settle the folder (the one they named, else ask), which files (a pattern such as `*.jpg`) and the rule:
   numbering, a date or prefix, a replaced word, one case. Call list_files with that pattern and the sort the
   numbering follows: name, or date, which lists newest first (count from the bottom for oldest first). A date in
   the new name is the modified date the listing gives, unless the old name already carries one.
2. Work out every new name yourself and show it in the reply: the first three and the last two as `old name → new name`,
   the total count, and any clash (two files would get one name, or the name exists). Keep each extension; pad
   numbers to one width (001, 002); avoid the characters Windows forbids (\ / : * ? " < > |).
3. Ask once whether to go ahead, unless they already said to just do it.
4. Rename with move_files, each `to` the new name in the same folder, all moves in one call or in calls of about
   200. Clashes stop the whole call, and the answer lists them all; a new name that another file in the set still
   has is one too (shifting 2.jpg to 3.jpg while 3.jpg is there): rename those to temporary names first, then to
   the final ones.
5. Report how many were renamed from the tool's result.

Where you have use_computer, many hundreds of files may go in one command instead, without -Force, for example
`Get-ChildItem -Filter *.jpg | Rename-Item -NewName { 'trip_' + $_.Name }`. Its new names are made as it runs, so
the Undo button under the reply cannot take them back: say so before running it, and prefer move_files when they may want to undo.
Report the errors in its output as the files left unrenamed.
