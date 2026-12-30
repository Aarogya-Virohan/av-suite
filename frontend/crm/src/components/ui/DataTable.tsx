'use client';

import React, { useState, useEffect, useRef } from 'react';
import { cn } from '../../lib/cn';
import { cardTable } from './card-table';
import { Search, ChevronLeft, ChevronRight, Loader2, ArrowUp, ArrowDown, ChevronsUpDown } from 'lucide-react';

export interface Column<T> {
  key: string;
  header: string;
  render?: (item: T) => React.ReactNode;
  /** Server sort key. A column with one gets a clickable header (server-side tables only). */
  sortKey?: string;
}

interface DataTableProps<T> {
  columns: Column<T>[];
  data: T[];
  searchField?: (item: T) => string;
  searchPlaceholder?: string;
  isLoading?: boolean;
  emptyMessage?: string;
  onRowClick?: (item: T) => void;
  // Server-side pagination support
  totalItems?: number;
  currentPage?: number;
  pageSize?: number;
  onPageChange?: (page: number) => void;
  onPageSizeChange?: (size: number) => void;
  // Server-side search support
  onSearchChange?: (term: string) => void;
  /** Search text kept outside the table (the URL); the box follows it. */
  searchValue?: string;
  // Server-side sort support: the active key and direction, and what a header click asks for.
  sort?: { key: string; order: 'asc' | 'desc' };
  onSortChange?: (key: string) => void;
}

const PAGE_SIZES = [5, 10, 25, 50, 75] as const;

/**
 * Which side of the sideways scroll area hides columns; null when all of them fit.
 * Watches the area and the table, so new rows, a closed menu or a turned tablet count too.
 */
function useHiddenColumns() {
  const scrollerRef = useRef<HTMLDivElement>(null);
  const [more, setMore] = useState<{ left: boolean; right: boolean } | null>(null);

  useEffect(() => {
    const el = scrollerRef.current;
    if (!el) return;
    const measure = () => {
      const hidden = el.scrollWidth - el.clientWidth;
      const next = hidden > 1 ? { left: el.scrollLeft > 1, right: el.scrollLeft < hidden - 1 } : null;
      setMore((prev) => (prev?.left === next?.left && prev?.right === next?.right ? prev : next));
    };
    measure();
    el.addEventListener('scroll', measure, { passive: true });
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(measure);
    observer?.observe(el);
    if (el.firstElementChild) observer?.observe(el.firstElementChild);
    return () => {
      el.removeEventListener('scroll', measure);
      observer?.disconnect();
    };
  }, []);

  const scrollBy = (direction: 1 | -1) => {
    const el = scrollerRef.current;
    el?.scrollBy({ left: direction * el.clientWidth * 0.8, behavior: 'smooth' });
  };

  return { scrollerRef, more, scrollBy };
}

export function DataTable<T extends { id: string }>({
  columns,
  data,
  searchField,
  searchPlaceholder = 'Search...',
  isLoading = false,
  emptyMessage = 'No records found.',
  onRowClick,
  totalItems,
  currentPage: serverPage,
  pageSize: serverPageSize = 10,
  onPageChange,
  onPageSizeChange,
  onSearchChange,
  searchValue,
  sort,
  onSortChange,
}: DataTableProps<T>) {
  const [searchTerm, setSearchTerm] = useState(searchValue ?? '');
  // The last text this table reported to the page. A searchValue equal to it is
  // only our own echo coming back through the URL and must not overwrite what
  // the user has typed since.
  const reported = React.useRef(searchValue ?? '');
  // Follow a search that changed outside the box (Clear, Back button).
  useEffect(() => {
    if (searchValue === undefined || searchValue === reported.current) return;
    reported.current = searchValue;
    setSearchTerm(searchValue);
  }, [searchValue]);
  const [clientPage, setClientPage] = useState(1);
  const [clientPageSize, setClientPageSize] = useState(10);

  // Debounce logic for server-side search
  useEffect(() => {
    if (onSearchChange) {
      const handler = setTimeout(() => {
        reported.current = searchTerm;
        onSearchChange(searchTerm);
      }, 400); // 400ms debounce
      return () => clearTimeout(handler);
    }
  }, [searchTerm, onSearchChange]);
  
  const isServerSide = totalItems !== undefined && onPageChange !== undefined;
  const currentPage = isServerSide ? (serverPage || 1) : clientPage;
  const pageSize = isServerSide ? serverPageSize : clientPageSize;
  // Rows per page (founder feedback C-27). Server-side tables show it only
  // when the page passes onPageSizeChange.
  const canChangePageSize = !isServerSide || !!onPageSizeChange;
  const handlePageSizeChange = (size: number) => {
    if (isServerSide) {
      onPageSizeChange?.(size);
      onPageChange?.(1);
    } else {
      setClientPageSize(size);
      setClientPage(1);
    }
  };

  const handlePageChange = (newPage: number) => {
    if (isServerSide && onPageChange) {
      onPageChange(newPage);
    } else {
      setClientPage(newPage);
    }
  };

  const filteredData = isServerSide ? data : data.filter((item) => {
    if (!searchTerm || !searchField) return true;
    return searchField(item).toLowerCase().includes(searchTerm.toLowerCase());
  });

  const totalPages = isServerSide 
    ? Math.ceil(totalItems / pageSize) || 1
    : Math.ceil(filteredData.length / pageSize) || 1;
    
  const paginatedData = isServerSide 
    ? data 
    : filteredData.slice((currentPage - 1) * pageSize, currentPage * pageSize);

  const entryCount = isServerSide ? totalItems : filteredData.length;
  const { scrollerRef, more, scrollBy } = useHiddenColumns();

  return (
    <div className="space-y-4">
      {/* Search Header */}
      {(searchField || onSearchChange) && (
        <div className="flex items-center justify-between gap-4 max-sm:flex-col max-sm:items-start max-sm:gap-2">
          <div className="relative max-w-md w-full max-sm:max-w-none">
            <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={searchTerm}
              onChange={(e) => {
                setSearchTerm(e.target.value);
                handlePageChange(1);
              }}
              placeholder={searchPlaceholder}
              className="h-10 w-full rounded-[10px] border border-line bg-card pl-9 pr-4 text-sm text-ink placeholder:text-transparent transition-colors focus:border-grove focus:outline-none focus:ring-2 focus:ring-grove/15 dark:border-slate-800 dark:bg-slate-900 dark:text-white"
            />
            {/* The hint is drawn here, not by the box: a box cuts a long hint inside a word,
                this ends it after a whole word with "...". */}
            {searchTerm === '' && (
              <span
                aria-hidden="true"
                className="pointer-events-none absolute left-9 right-4 top-1/2 line-clamp-1 -translate-y-1/2 text-sm text-slate-400"
              >
                {searchPlaceholder}
              </span>
            )}
          </div>
          <span className="shrink-0 text-xs font-medium text-muted">
            Showing {entryCount} {entryCount === 1 ? 'entry' : 'entries'}
          </span>
        </div>
      )}

      {/* Table Container */}
      <div className="overflow-hidden rounded-2xl border border-line bg-card shadow-card dark:border-slate-800 dark:bg-slate-900">
        {/* Columns that do not fit are said out loud, with buttons: tablets hide the scroll bar. */}
        {more && (
          <div className="flex items-center justify-between gap-3 border-b border-line bg-canvas/60 py-1 pl-5 pr-2 text-xs font-medium text-muted max-md:hidden xl:hidden dark:border-slate-800 dark:bg-slate-950">
            <span>{more.right ? 'More columns on the right' : 'More columns on the left'}</span>
            <span className="flex items-center gap-1">
              <button
                type="button"
                aria-label="Show columns on the left"
                disabled={!more.left}
                onClick={() => scrollBy(-1)}
                className="grid h-10 w-10 cursor-pointer place-items-center rounded-lg text-ink-2 transition-colors hover:bg-canvas disabled:cursor-not-allowed disabled:opacity-40"
              >
                <ChevronLeft className="h-4 w-4" />
              </button>
              <button
                type="button"
                aria-label="Show columns on the right"
                disabled={!more.right}
                onClick={() => scrollBy(1)}
                className="grid h-10 w-10 cursor-pointer place-items-center rounded-lg text-ink-2 transition-colors hover:bg-canvas disabled:cursor-not-allowed disabled:opacity-40"
              >
                <ChevronRight className="h-4 w-4" />
              </button>
            </span>
          </div>
        )}
        <div ref={scrollerRef} className="overflow-x-auto">
          {/*
            Below md the same table is drawn as cards (phone, 390 px): table, body, row and
            cell become blocks, the header row is kept for screen readers but hidden, and each
            cell shows its column header as a label (data-label). Rows are rendered once. Block
            display drops the table semantics, so the roles are written out. From md up nothing
            changes.
          */}
          <table role="table" className={cn('w-full text-left border-collapse', cardTable.table)}>
            <thead role="rowgroup" className={cardTable.thead}>
              <tr role="row" className="border-b border-line bg-canvas/60 dark:border-slate-800 dark:bg-slate-950">
                {columns.map((col) => {
                  const sortable = isServerSide && !!col.sortKey && !!onSortChange;
                  const active = sortable && sort?.key === col.sortKey;
                  return (
                    <th
                      key={col.key}
                      role="columnheader"
                      aria-sort={active ? (sort?.order === 'asc' ? 'ascending' : 'descending') : undefined}
                      className="whitespace-nowrap px-5 py-3 text-[11px] font-semibold uppercase tracking-[0.08em] text-muted dark:text-slate-400"
                    >
                      {sortable ? (
                        <button
                          type="button"
                          onClick={() => onSortChange?.(col.sortKey as string)}
                          className={`inline-flex cursor-pointer items-center gap-1 uppercase tracking-[0.08em] transition-colors hover:text-ink ${active ? 'text-ink' : ''}`}
                        >
                          {col.header}
                          {active ? (
                            sort?.order === 'asc' ? (
                              <ArrowUp className="h-3 w-3" aria-hidden="true" />
                            ) : (
                              <ArrowDown className="h-3 w-3" aria-hidden="true" />
                            )
                          ) : (
                            <ChevronsUpDown className="h-3 w-3 opacity-40" aria-hidden="true" />
                          )}
                        </button>
                      ) : (
                        col.header
                      )}
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody
              role="rowgroup"
              className={cn('divide-y divide-line-soft text-sm dark:divide-slate-800', cardTable.tbody)}
            >
              {isLoading ? (
                <tr role="row" className={cardTable.messageRow}>
                  <td role="cell" colSpan={columns.length} className={cn('px-5 py-10 text-center text-muted', cardTable.messageCell)}>
                    <div className="flex items-center justify-center gap-2">
                      <Loader2 className="h-5 w-5 animate-spin text-grove" />
                      <span>Loading records...</span>
                    </div>
                  </td>
                </tr>
              ) : paginatedData.length === 0 ? (
                <tr role="row" className={cardTable.messageRow}>
                  <td role="cell" colSpan={columns.length} className={cn('px-5 py-10 text-center text-muted', cardTable.messageCell)}>
                    {emptyMessage}
                  </td>
                </tr>
              ) : (
                paginatedData.map((item) => (
                  <tr
                    key={item.id}
                    role="row"
                    onClick={() => onRowClick && onRowClick(item)}
                    // Only rows that open something get a hover state, so read-only
                    // tables do not look clickable (C-03).
                    className={cn(
                      cardTable.row,
                      onRowClick && 'cursor-pointer transition-colors hover:bg-canvas/70 dark:hover:bg-slate-800/50',
                    )}
                  >
                    {columns.map((col) => (
                      <td
                        key={col.key}
                        role="cell"
                        data-label={col.header || undefined}
                        className={cn(
                          'px-5 py-3.5 text-ink-2 dark:text-slate-200',
                          // Card cell: "LABEL  value". No header, no label: the value gets the whole line.
                          cardTable.cell,
                          col.header && cardTable.cellLabel,
                        )}
                      >
                        <div className={cardTable.value}>
                          {col.render
                            ? col.render(item)
                            : (item as Record<string, unknown>)[col.key] != null
                            ? String((item as Record<string, unknown>)[col.key])
                            : '-'}
                        </div>
                      </td>
                    ))}
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination Footer */}
        <div className="flex items-center justify-between border-t border-line px-5 py-3 text-xs max-sm:flex-wrap max-sm:gap-y-3 dark:border-slate-800 dark:bg-slate-950/50">
          <div className="flex items-center gap-4">
            <span className="text-muted">
              Page {currentPage} of {totalPages}
            </span>
            {canChangePageSize && (
              <label className="flex items-center gap-1.5 text-muted">
                <span>Rows per page</span>
                <select
                  value={pageSize}
                  onChange={(e) => handlePageSizeChange(Number(e.target.value))}
                  className="h-10 cursor-pointer rounded-lg border border-line bg-card px-2 text-xs font-semibold text-ink-2 transition-colors sm:h-8 hover:border-slate-300 focus:border-grove focus:outline-none dark:border-slate-700 dark:bg-slate-800"
                >
                  {PAGE_SIZES.map((n) => (
                    <option key={n} value={n}>
                      {n}
                    </option>
                  ))}
                </select>
              </label>
            )}
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={() => handlePageChange(Math.max(1, currentPage - 1))}
              disabled={currentPage === 1}
              aria-label="Previous page"
              className="grid h-10 w-10 cursor-pointer place-items-center rounded-lg border border-line bg-card text-ink-2 transition-colors sm:h-8 sm:w-8 hover:bg-canvas disabled:cursor-not-allowed disabled:opacity-40 dark:border-slate-700 dark:bg-slate-800"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
            <button
              onClick={() => handlePageChange(Math.min(totalPages, currentPage + 1))}
              disabled={currentPage === totalPages}
              aria-label="Next page"
              className="grid h-10 w-10 cursor-pointer place-items-center rounded-lg border border-line bg-card text-ink-2 transition-colors sm:h-8 sm:w-8 hover:bg-canvas disabled:cursor-not-allowed disabled:opacity-40 dark:border-slate-700 dark:bg-slate-800"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
