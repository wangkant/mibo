# Photos and videos by date

Nothing is moved before they have seen the plan, and nothing is deleted.

1. Settle the folder (Pictures when they named none, or the phone-import or camera folder they name), whether its
   subfolders are included, and the grouping: `2025\2025-03` by month unless they ask for year only.
2. list_files sort date, recursive only when subfolders are included, once per kind with a pattern (*.jpg,
   *.jpeg, *.png, *.heic, *.webp, *.gif, *.mp4, *.mov). A listing shows at most 300 rows; for a larger set list
   by month with a pattern such as `IMG_202503*`, or, where you have use_computer, count first with
   `Get-ChildItem -File -Recurse | Group-Object { $_.LastWriteTime.ToString('yyyy-MM') } | Select-Object Name, Count`.
3. Take each file's date from its name when it carries one (IMG_20250312_..., IMG-20250312-WA0001 (WhatsApp),
   Screenshot_2025-03-12, VID_20250312), else from the modified date. Tell them in one line that the modified date
   can be the copy date, not the shooting date.
4. Propose before moving: the folders with how many files go to each, and the files dated only by the modified
   date. Ask whether to go ahead unless they already said to.
5. Move with move_files, each `to` the month folder ending in a backslash (`2025\2025-03\`), up to about 200 moves
   per call. Names already in the month folder stop the whole call, and the answer lists them all: call again
   without those files and tell them which. For a large set tick off the batches with update_plan. Leave files changed in the last hour,
   files already in a year folder, and anything not a photo or video.
6. List likely duplicates (the same name with " (1)", or the same size and date) and let them decide.
7. End with the counts per folder, taken from the results.
