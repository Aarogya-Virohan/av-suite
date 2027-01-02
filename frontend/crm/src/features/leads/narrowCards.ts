/**
 * cardTable (components/ui/card-table.ts) draws a table as cards on a phone. On
 * a tablet the menu leaves a table little more room than on a phone, so the
 * columns at the right were hidden. These are the same classes, switched by the
 * width of the box around the table: put `@container` on that box and use both.
 * Written out twice because Tailwind only finds complete class names.
 */
/** For the leads table (five columns, two controls). */
export const narrowCards = {
  table: '@max-[780px]:block',
  thead: '@max-[780px]:sr-only',
  tbody: '@max-[780px]:flex @max-[780px]:flex-col @max-[780px]:gap-3 @max-[780px]:divide-y-0 @max-[780px]:p-3',
  row: '@max-[780px]:block @max-[780px]:rounded-xl @max-[780px]:border @max-[780px]:border-line @max-[780px]:bg-card @max-[780px]:px-3.5 @max-[780px]:py-2.5',
  messageRow: '@max-[780px]:block',
  messageCell: '@max-[780px]:block @max-[780px]:px-3',
  cell: '@max-[780px]:flex @max-[780px]:items-start @max-[780px]:gap-3 @max-[780px]:px-0 @max-[780px]:py-1.5',
  cellLabel:
    '@max-[780px]:before:w-24 @max-[780px]:before:shrink-0 @max-[780px]:before:pt-0.5 @max-[780px]:before:text-[11px] @max-[780px]:before:font-semibold @max-[780px]:before:uppercase @max-[780px]:before:tracking-[0.08em] @max-[780px]:before:text-muted @max-[780px]:before:content-[attr(data-label)]',
  value: '@max-[780px]:min-w-0 @max-[780px]:flex-1 @max-[780px]:[overflow-wrap:anywhere]',
} as const;

/** For the visits table of the dashboard (four short columns). */
export const narrowVisitCards = {
  table: '@max-[560px]:block',
  thead: '@max-[560px]:sr-only',
  tbody: '@max-[560px]:flex @max-[560px]:flex-col @max-[560px]:gap-3 @max-[560px]:divide-y-0 @max-[560px]:p-3',
  row: '@max-[560px]:block @max-[560px]:rounded-xl @max-[560px]:border @max-[560px]:border-line @max-[560px]:bg-card @max-[560px]:px-3.5 @max-[560px]:py-2.5',
  messageRow: '@max-[560px]:block',
  messageCell: '@max-[560px]:block @max-[560px]:px-3',
  cell: '@max-[560px]:flex @max-[560px]:items-start @max-[560px]:gap-3 @max-[560px]:px-0 @max-[560px]:py-1.5',
  cellLabel:
    '@max-[560px]:before:w-24 @max-[560px]:before:shrink-0 @max-[560px]:before:pt-0.5 @max-[560px]:before:text-[11px] @max-[560px]:before:font-semibold @max-[560px]:before:uppercase @max-[560px]:before:tracking-[0.08em] @max-[560px]:before:text-muted @max-[560px]:before:content-[attr(data-label)]',
  value: '@max-[560px]:min-w-0 @max-[560px]:flex-1 @max-[560px]:[overflow-wrap:anywhere]',
} as const;
