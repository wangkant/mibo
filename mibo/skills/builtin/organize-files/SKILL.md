---
name: organize-files
description: Sorts a folder's files into subfolders by kind, files photos and videos by year and month, or renames many files to one pattern, showing the plan before anything moves. Use when asked to tidy, sort or file a folder, or to rename many files.
license: Apache-2.0
---

# Organizing files

Three jobs, one way of working: look first and change nothing, show the plan, act on their yes, and report from
the tool results. The folder is the one they named; Downloads when they named it or named none.

- Sorting a folder into subfolders by kind: the steps below.
- Photos and videos by date: read references/photos.md (use_skill with that file) and follow it.
- Renaming many files to one pattern: read references/rename.md and follow it. One file is just move_files.

## Sorting a folder by kind

1. list_files on the folder shows what kinds of files are there; sorted by size it shows the ten largest, with
   their dates.
2. Propose a plan in your reply, in a few lines: the subfolders (named in their language), how many files go to
   each, and the large old files they may no longer need. Ask whether to go ahead. Move nothing in this turn
   unless they already said to just do it.
3. When they agree, move the files with move_files, many moves in one call, each `to` the subfolder ending in a
   backslash. Leave files still downloading (.crdownload, .part, .tmp) and files changed in the last hour where
   they are.
4. Delete nothing unasked. List duplicates (the same name with " (1)", or the same size and name) and large old
   installers, and let them decide.
5. End with what moved where, in two or three lines, taken from the tool results rather than from the plan.

Kinds: images jpg jpeg png gif webp heic bmp svg; documents pdf doc docx xls xlsx ppt pptx txt md csv;
installers exe msi; archives zip rar 7z gz; video mp4 mov mkv avi webm; audio mp3 wav flac m4a aac.
