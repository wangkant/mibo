Make the workbook they will go on working in: clear at a glance, and right when a number changes. How is yours to decide.

## What good is

- What they may change stands apart and looks it; everything worked out from it is a formula, never a number you worked
  out yourself, and holds no such number inside. A cell that takes one of a few values offers them (DataValidation). A
  name (`Ticket`) reads better in a formula than `$C$11`.
- One kind of thing a sheet, one record a row, headers that say the unit; what matters first on the first sheet.
- Numbers as numbers and dates as dates, in the format they are read in; an ID or a phone number as text.
- Columns as wide as what they hold, headers frozen over a long table, a filter where one is of use, the page set so
  that it prints whole.
- Charts are Excel's own (openpyxl.chart), titled, drawn from the cells and placed where they cover none; a line far above
  the bars gets an axis or a chart of its own.
- Checked: read the values in the pictures, and one or two totals by another way. The app puts the
  results of the formulas in the file once the script has ended, and tells you which it could not work out.

## Worth knowing

- openpyxl's charts show their axes only with `chart.x_axis.delete = False` and the same for y.
- LibreOffice and older versions of Excel do not know the newest functions: keep to the common ones.

present_files the workbook alone, and say in a sentence or two what each sheet holds.

## Changing
- Anything more, such as sheets, charts or formats: open it with openpyxl in run_python, keep its sheets, formats and names, and
  save it under a new name. What openpyxl does not keep (pivot tables, slicers, macros) is lost when it saves: change such a
  file with edit_file alone.
