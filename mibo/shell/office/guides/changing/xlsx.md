## Changing a workbook they have

- read_file it first: each sheet under its name, each cell as `B3=value`, a formula in brackets after its value.
- edit_file replaces text within one cell. A whole cell's value replaced by a number, a date or a formula is held
  as that. Name a cell by its place where its value stands in others too: old_string `B4=3200`, new_string `3500`; an
  empty cell is filled with old_string `B6=`; a sheet's name goes first, as in `Budget!B4=3200`.
- To translate it or make another version, copy it with move_files (copy true) and edit the copy: written anew it
  loses its charts and look.
- Several cells go in one call by their places, a tab or a new line between them: old_string `A2=Kim`, tab, `B2=70`,
  new_string `A2=Lin`, tab, `B2=90`. Sort a list this way: it keeps the sheet's look, which a file written anew loses.
- Rows are added by filling the empty cells under the last one; a table grows with them.
- present_files it again after the change.
