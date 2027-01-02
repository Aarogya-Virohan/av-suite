/**
 * Class names that draw a table as cards on a phone (below md) and change nothing from md up.
 * Same markup, restyled: the table, body, row and cell become blocks, the header row is kept for
 * screen readers but hidden, and a cell shows its column header as a label through
 * `data-label`. Block display drops the table semantics, so a table that uses these also sets
 * the roles (table, rowgroup, row, columnheader, cell).
 */
export const cardTable = {
  table: 'max-md:block',
  thead: 'max-md:sr-only',
  tbody: 'max-md:flex max-md:flex-col max-md:gap-3 max-md:divide-y-0 max-md:p-3',
  row: 'max-md:block max-md:rounded-xl max-md:border max-md:border-line max-md:bg-card max-md:px-3.5 max-md:py-2.5',
  /** A loading or empty row: one full-width block whose text wraps. */
  messageRow: 'max-md:block',
  messageCell: 'max-md:block max-md:px-3',
  /** A cell: "LABEL  value" on one line. No label (no data-label) = the value takes the whole line. */
  cell: 'max-md:flex max-md:items-start max-md:gap-3 max-md:px-0 max-md:py-1.5',
  cellLabel:
    'max-md:before:w-[96px] max-md:before:shrink-0 max-md:before:pt-0.5 max-md:before:text-[11px] max-md:before:font-semibold max-md:before:uppercase max-md:before:tracking-[0.08em] max-md:before:text-muted max-md:before:content-[attr(data-label)]',
  /**
   * Wraps the cell content so a cell with several children stays one value. Pages write their
   * cells for a wide table (one line, "..." at the end); on a card there is room below instead,
   * so here text wraps and is never cut, a button that does not fit next to its text goes to the
   * next line, and buttons and selects are at least 40 px for a finger. Button labels are not
   * broken inside a word.
   */
  value: [
    'max-md:min-w-0 max-md:flex-1 max-md:[overflow-wrap:anywhere]',
    'max-md:[&_.truncate]:whitespace-normal max-md:[&_.whitespace-nowrap:not(button)]:whitespace-normal',
    'max-md:[&_:has(>button)]:flex-wrap max-md:[&_svg]:shrink-0',
    'max-md:[&_button]:min-h-10 max-md:[&_button]:min-w-10 max-md:[&_button]:[overflow-wrap:normal] max-md:[&_select]:min-h-10',
  ].join(' '),
} as const;
