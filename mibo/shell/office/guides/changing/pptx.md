## Changing a deck they have

- read_file it first: its design comes as front matter, each slide under a `[slide n]` line.
- edit_file replaces text within one paragraph or table cell, or a design line (`primary: #1B3A5C`) to
  recolour the whole deck; the slides keep their design.
- To translate it or make another version, copy it with move_files (copy true) and edit the copy: written anew it
  loses its charts, pictures and look.
- Look at the pictures it returns, then present_files it again.
