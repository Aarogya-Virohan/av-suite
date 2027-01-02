'use client';

import React from 'react';
import { ArrowDown, ArrowUp, ChevronDown, SlidersHorizontal, X } from 'lucide-react';
import { cn } from '../../lib/cn';
import type { Order } from '../../lib/list-state';

export interface Option {
  value: string;
  label: string;
}

const control =
  'h-10 w-full min-w-0 rounded-[10px] border border-line bg-card px-3 text-sm text-ink-2 transition-colors hover:border-slate-300 focus:border-grove focus:outline-none focus:ring-2 focus:ring-grove/15 dark:border-slate-800 dark:bg-slate-900 dark:text-white';

function Field({ label, className, children }: { label: string; className?: string; children: React.ReactNode }) {
  return (
    <label className={cn('flex min-w-0 flex-col gap-1', className)}>
      <span className="text-[11px] font-semibold uppercase tracking-[0.08em] text-muted">{label}</span>
      {children}
    </label>
  );
}

/**
 * The row of sort and filter controls above a list. From `sm` up it is one row, as ever.
 * On a phone the controls are folded behind a "Filters" button (closed at start) so the
 * list is the first thing on the screen. Same controls, same state, same URL; they exist
 * once in the page. The count and Clear stay visible while it is closed.
 */
export function ListToolbar({
  children,
  active,
  onClear,
}: {
  children: React.ReactNode;
  /** How many things differ from the default list; the Clear button shows when above 0. */
  active: number;
  onClear: () => void;
}) {
  const [open, setOpen] = React.useState(false);
  const panelId = React.useId();
  return (
    <div
      role="group"
      aria-label="Sort and filter"
      className="grid grid-cols-2 items-end gap-2 sm:flex sm:flex-wrap"
    >
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((o) => !o)}
        className={cn(
          'inline-flex h-10 cursor-pointer items-center justify-center gap-1.5 rounded-[10px] border border-line bg-card px-3 text-xs font-semibold text-ink-2 transition-colors hover:bg-canvas max-sm:-order-2 sm:hidden',
          active > 0 ? 'col-span-1' : 'col-span-2',
        )}
      >
        <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
        {active > 0 ? `Filters (${active})` : 'Filters'}
        <ChevronDown className={cn('h-3.5 w-3.5 transition-transform', open && 'rotate-180')} aria-hidden="true" />
      </button>
      <div id={panelId} className={cn('contents', !open && 'max-sm:hidden')}>
        {children}
      </div>
      {active > 0 && (
        <button
          type="button"
          onClick={onClear}
          className="col-span-1 inline-flex h-10 cursor-pointer items-center justify-center gap-1.5 rounded-[10px] border border-line bg-card px-3 text-xs font-semibold text-ink-2 transition-colors hover:bg-canvas max-sm:-order-1"
        >
          <X className="h-3.5 w-3.5" aria-hidden="true" />
          Clear ({active})
        </button>
      )}
    </div>
  );
}

/** Pick what to sort by, and flip the direction. */
export function SortControl({
  options,
  sort,
  order,
  onChange,
}: {
  options: readonly Option[];
  sort: string;
  order: Order;
  onChange: (sort: string, order: Order) => void;
}) {
  return (
    <Field label="Sort by" className="col-span-2 sm:col-span-1 sm:w-52">
      <div className="flex gap-2">
        <select
          aria-label="Sort by"
          value={sort}
          onChange={(e) => onChange(e.target.value, order)}
          className={cn(control, 'cursor-pointer')}
        >
          {options.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
        <button
          type="button"
          onClick={() => onChange(sort, order === 'asc' ? 'desc' : 'asc')}
          aria-label={order === 'asc' ? 'Ascending, switch to descending' : 'Descending, switch to ascending'}
          title={order === 'asc' ? 'Ascending' : 'Descending'}
          className="grid h-10 w-10 shrink-0 cursor-pointer place-items-center rounded-[10px] border border-line bg-card text-ink-2 transition-colors hover:bg-canvas dark:border-slate-800 dark:bg-slate-900"
        >
          {order === 'asc' ? <ArrowUp className="h-4 w-4" /> : <ArrowDown className="h-4 w-4" />}
        </button>
      </div>
    </Field>
  );
}

export function FilterSelect({
  label,
  value,
  options,
  allLabel,
  onChange,
  wide = false,
}: {
  label: string;
  value: string;
  options: readonly Option[];
  /** Text of the "no filter" choice, e.g. "All statuses". */
  allLabel: string;
  onChange: (value: string) => void;
  /** For choices too long for the usual width. */
  wide?: boolean;
}) {
  return (
    <Field label={label} className={wide ? 'col-span-2 sm:w-64' : 'sm:w-44'}>
      <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} className={cn(control, 'cursor-pointer')}>
        <option value="">{allLabel}</option>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </Field>
  );
}

/** From and to, each on its own labelled input; `to` cannot be before `from`. */
export function DateRangeFilter({
  label,
  from,
  to,
  onChange,
}: {
  label: string;
  from: string;
  to: string;
  onChange: (range: { from: string; to: string }) => void;
}) {
  return (
    <>
      <Field label={`${label} from`} className="sm:w-40">
        <input
          type="date"
          aria-label={`${label} from`}
          value={from}
          max={to || undefined}
          onChange={(e) => onChange({ from: e.target.value, to })}
          className={control}
        />
      </Field>
      <Field label={`${label} to`} className="sm:w-40">
        <input
          type="date"
          aria-label={`${label} to`}
          value={to}
          min={from || undefined}
          onChange={(e) => onChange({ from, to: e.target.value })}
          className={control}
        />
      </Field>
    </>
  );
}
