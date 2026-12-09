---
name: excel-workbook
description: Puts figures, lists or records (a budget, a schedule, an expense log) into an Excel workbook (.xlsx) with live formulas, or changes one they have. Use whenever they ask for a spreadsheet or an Excel file, in any language.
license: Apache-2.0
---

# Making an Excel workbook

The workbook is write_file on a path ending in .xlsx; its content is Markdown tables and the app makes the
finished file: the header styled and frozen, a filter on each table, every column as wide as what it holds.
Never open Excel, and never write an openpyxl or other script for it. Headers and text are in the language they
use.

1. Gather first: what the table is for and what one row is (one expense, one person, one day). Read the files
   they name and look things up before writing; use only figures from there. Ask one question only when the
   table turns on it.
2. Save it in scratch, unless they named a folder, under a name in their language that says what it is.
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

## Changing a workbook they have

- read_file it first: each cell comes as `B3=value`.
- edit_file replaces text within one cell. A whole cell's value replaced by a number, a date or a formula is held
  as that.
- To add rows or restructure it, write a new file under a new name, unless they asked for theirs to be replaced.
- present_files it again after the change.

Charts, pivot tables, macros and colour rules are not made: say so when asked, and suggest adding them in
Excel, or put the chart in a PowerPoint deck.
