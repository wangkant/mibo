The workbook is write_file on a path ending in .xlsx; its content is Markdown tables and the app makes the
finished file: the header styled and frozen, a filter on each table, every column as wide as what it holds.
Headers and text are in the language they use.

1. Decide what one row represents. Use only supported figures.
   Use supplied material. read_file named sources directly. Look up only missing facts. Skip shell and scans.
2. write_file a descriptive name in their language with folder="scratch" unless they chose a save location.
3. One sheet per table. A `# Expenses` line names the sheet the table under it fills (at most 31 characters,
   none of / \ ? * [ ] :). The first row is the header, then one record per row, every row with the same columns:
   ```
   # Expenses
   | Date | Item | Category | Amount (USD) |
   |---|---|---|---|
   | 2026-11-01 | Rent | Housing | 3200 |
   | 2026-11-03 | Groceries | Food | 286.50 |
   | Total | | | =SUM(D2:D3) |
   ```
4. Values as Excel should hold them:
   - Numbers plain, without units in the cell; the unit goes in the header. The cell keeps the format they are
     written in: `286.50` two decimals, `12,345` with thousands separators.
   - Dates as `2026-11-22`, percentages as `12.5%`; a column of shares worked out by formulas has `(%)` in its
     header (`Share (%)`), so they show as percentages.
   - A number that is a name (an ID, a phone number, a postcode) goes after an apostrophe, as typed in Excel:
     `'13812345678` stays text, written as it is.
5. Totals, averages and anything worked out from other cells are formulas, never sums you did yourself:
   `=SUM(C2:C31)`, `=AVERAGE(D2:D13)`, `=C2*D2`, `=SUMIF(C2:C31,"Food",D2:D31)`; another sheet as
   `='Expenses'!D4`. Cells are named as Excel names them: the column letter and the row number, the header being
   row 1. Put totals in the last row. Check each formula points at the rows the data is really in.
6. A workbook is made without front matter. If a cell is wrong (a formula Excel cannot read, a sheet that is not
   there), nothing is written and the result names the cells: correct them and write the whole text again.
7. read_file the workbook once to check the values and formulas landed where you meant. Then present_files it
   alone and say in a sentence or two what each sheet holds.

Not made this way: charts, pivot tables, macros and colour rules; a chart can go in a PowerPoint deck.

## Changing
- To restructure it, write a new file under a new name.
