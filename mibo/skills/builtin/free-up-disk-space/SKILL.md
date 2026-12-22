---
name: free-up-disk-space
description: Finds what takes the most space in the person's own folders and deletes only the items they pick; system files and programs are left alone. Use when the disk is full or Windows warns of low space.
license: Apache-2.0
---

# Finding what fills the disk

Measure first, change nothing until they pick. Windows, Program Files and the app's own folder are never touched.

1. Free space per drive with use_computer, where you have that tool:
   `Get-PSDrive -PSProvider FileSystem | Select-Object Name, @{n='UsedGB';e={[math]::Round($_.Used/1GB,1)}}, @{n='FreeGB';e={[math]::Round($_.Free/1GB,1)}}`
   and say which drive is short. Without it (macOS, Linux), start with step 2 and leave out what needs the drive's
   own figures; the system's storage settings show those.
2. list_files with folder desktop, documents, downloads, pictures, videos and music in turn, sort size. Each
   subfolder comes with its total; the first line counts only the files directly inside, so a folder's size is
   that plus its subfolders. Go one level into the largest two or three. Then list_files recursive, sort size,
   on the largest folders for the 15 largest files.
3. Add up what you measured and set it against the drive's used space. The rest is programs, Windows and app
   data, which cannot be read here (a whole drive or a system folder is never granted): say so in one line.
4. Report in a short table: where the space is (folder, GB), then the likely candidates with size and date: old
   installers (.exe, .msi) in Downloads, copies with " (1)", large videos, archives already unpacked. Never call
   anything junk on a guess.
5. Wait for them to pick. Then delete_files only the items they named.
6. Say plainly that the Recycle Bin still holds the space until it is emptied. Emptying it is a deletion nothing
   restores: ask in the chat every time, or suggest they empty it themselves.
7. End with the space freed, taken from a second Get-PSDrive, or from the sizes listed before; never a guess.

Never clear system caches or uninstall programs; point them to the system's storage settings for those.
