## Changing a document they have

- read_file it first. edit_file replaces text within one paragraph or one table cell, exactly as read_file shows
  it (no line numbers); the paragraph keeps its style and the words around the change keep their look.
- To add a paragraph after one, give that paragraph as old_string and the same paragraph, a new line and the new
  one as new_string: the new one takes the same style.
- A table row is shown as `| a | b |`; change one cell by its words, or give the whole row as old_string and as it is to be as
  new_string, which also fills an empty cell: `| Name |  |` to `| Name | Kim Lee |`.
- To translate it or make another version of one with pictures, headers or a look of its own, copy it with move_files
  (copy true) and edit the copy: written anew it loses them.
- Look at the pages it returns, then present_files it again.
