'use client';

import React, { useCallback, useEffect, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { ChevronDown, X } from 'lucide-react';
import { PATIENTS_QUERY_KEY, usePatientCaseId } from '../api';
import { apiClient } from '../../../lib/api-client';
import { hasCapability } from '../../../config/permissions';
import { useAuthStore } from '../../../store';
import { FieldLabel, inputClass } from '../../../components/ui/brand';
import { displayPhone } from '../../../lib/phone';
import { normalizePatientSearch } from '../../../lib/patientNumber';
import { cn } from '../../../lib/cn';
import type { Patient } from '../../../types/api';

const PAGE_SIZE = 20;
const DEBOUNCE_MS = 250;

type Page = { data: Patient[]; meta: { total: number } };

/** What the server is asked for: spaces tidied, a Patient ID turned into its digits. */
function searchTerm(text: string): string {
  return normalizePatientSearch(text.trim().replace(/\s+/g, ' '));
}

/** 3 to 6 digits and nothing else: the server matches phone numbers from 7 digits on. */
function isShortNumber(text: string): boolean {
  return /^\+?[\d\s()-]+$/.test(text.trim()) && /^\d{3,6}$/.test(text.replace(/\D/g, ''));
}

const patientName = (p: Patient) => [p.first_name, p.last_name].filter(Boolean).join(' ');

function useDebounced(value: string, delay: number): string {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setDebounced(value), delay);
    return () => clearTimeout(t);
  }, [value, delay]);
  return debounced;
}

interface PatientSearchFieldProps {
  id: string;
  label: string;
  /** The chosen patient id, '' for none. */
  value: string;
  onChange: (id: string) => void;
  onBlur?: () => void;
  /** react-hook-form's field.ref: a missing patient moves focus to the button. */
  buttonRef?: React.RefCallback<HTMLButtonElement>;
  error?: string;
  /*
   * For a filter above a list. The forms use none of these.
   */
  /** The name of `value` when it was not picked here (it came from the address). */
  chosenLabel?: string;
  /** Text while nobody is chosen. */
  emptyLabel?: string;
  /** Shows a button that takes the choice back. */
  onClear?: () => void;
  /** Looks like the other filters, and the list floats over the page below. */
  filter?: boolean;
}

/** Patient field that searches the whole clinic on the server (D-050). */
export function PatientSearchField({
  id,
  label,
  value,
  onChange,
  onBlur,
  buttonRef,
  error,
  chosenLabel,
  emptyLabel = 'Select patient…',
  onClear,
  filter = false,
}: PatientSearchFieldProps) {
  const [open, setOpen] = useState(false);
  // The whole patient, so the name stays when a later search no longer lists them.
  const [chosen, setChosen] = useState<Patient | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement | null>(null);
  const caseId = usePatientCaseId();
  const shown = chosen && chosen.id === value ? chosen : null;

  const setButton = useCallback(
    (el: HTMLButtonElement | null) => {
      button.current = el;
      buttonRef?.(el);
    },
    [buttonRef],
  );

  const closeToButton = useCallback(() => {
    flushSync(() => setOpen(false));
    button.current?.focus();
  }, []);

  useEffect(() => {
    if (!open) return;
    const outside = (e: MouseEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false);
    };
    // Capture phase: the drawer also listens for Escape on window, and the
    // first Escape must close only this list, wherever the focus is.
    const escape = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      e.preventDefault();
      e.stopPropagation();
      closeToButton();
    };
    document.addEventListener('mousedown', outside);
    window.addEventListener('keydown', escape, true);
    return () => {
      document.removeEventListener('mousedown', outside);
      window.removeEventListener('keydown', escape, true);
    };
  }, [open, closeToButton]);

  const clearable = !!onClear && !!value;

  return (
    <div
      ref={rootRef}
      className={filter ? 'relative min-w-0' : undefined}
      onBlur={(e) => {
        // No relatedTarget: the window lost focus (or nothing took it). Keep the typed text.
        const next = e.relatedTarget as Node | null;
        if (!next || rootRef.current?.contains(next)) return;
        setOpen(false);
        onBlur?.();
      }}
    >
      {filter ? (
        <label htmlFor={id} className="mb-1 block text-[11px] font-semibold uppercase tracking-[0.08em] text-muted">
          <span id={`${id}-label`}>{label}</span>
        </label>
      ) : (
        <FieldLabel htmlFor={id}>
          <span id={`${id}-label`}>{label}</span>
        </FieldLabel>
      )}
      {open ? (
        <PatientResults
          id={id}
          labelId={`${id}-label`}
          floating={filter}
          onTab={closeToButton}
          onPick={(p) => {
            flushSync(() => {
              setChosen(p);
              onChange(p.id);
            });
            closeToButton();
          }}
        />
      ) : (
        <button
          id={id}
          ref={setButton}
          type="button"
          onClick={() => setOpen(true)}
          aria-haspopup="listbox"
          aria-labelledby={`${id}-label ${id}-value`}
          aria-describedby={error ? `${id}-error` : undefined}
          className={cn(inputClass, 'flex h-auto min-h-10 cursor-pointer items-center gap-2 py-2 text-left', error && 'border-danger', clearable && 'pr-10')}
        >
          <span id={`${id}-value`} className="min-w-0 flex-1 break-words">
            {shown ? (
              <>
                <span className="font-semibold">{patientName(shown)}</span>{' '}
                <span className="whitespace-nowrap text-xs text-muted">{caseId(shown.display_number)}</span>
              </>
            ) : value && chosenLabel ? (
              chosenLabel
            ) : (
              emptyLabel
            )}
          </span>
          {!clearable && <ChevronDown className="h-4 w-4 shrink-0 text-muted" aria-hidden />}
        </button>
      )}
      {clearable && !open && (
        <button
          type="button"
          onClick={() => {
            onClear();
            button.current?.focus();
          }}
          aria-label="Clear patient"
          className="absolute bottom-0 right-0 grid h-10 w-10 cursor-pointer place-items-center rounded-[10px] text-muted hover:text-ink"
        >
          <X className="h-4 w-4" aria-hidden />
        </button>
      )}
      {error && (
        <p id={`${id}-error`} className="mt-1.5 text-xs font-medium text-danger">
          {error}
        </p>
      )}
    </div>
  );
}

/** The box and the list. Mounted only while open, so nothing is requested or kept while closed. */
function PatientResults({
  id,
  labelId,
  floating,
  onPick,
  onTab,
}: {
  id: string;
  labelId: string;
  floating: boolean;
  onPick: (patient: Patient) => void;
  onTab: () => void;
}) {
  const [text, setText] = useState('');
  // The row marked with the arrows, by id: rows may move when the list reloads.
  const [markedId, setMarkedId] = useState<string | null>(null);
  const caseId = usePatientCaseId();
  // Subscribed, so the list follows the permissions when they arrive or change.
  useAuthStore((s) => s.capabilities);
  const canView = hasCapability('patients.view');
  const term = searchTerm(text);
  const asked = useDebounced(term, DEBOUNCE_MS);

  const query = useQuery({
    queryKey: [...PATIENTS_QUERY_KEY, 'picker', asked],
    queryFn: async ({ signal }) => {
      const res = await apiClient.get('/patients', {
        params: { search: asked || undefined, page: 1, page_size: PAGE_SIZE, sort: 'created', order: 'desc' },
        signal,
      });
      return res.data as Page;
    },
    enabled: canView,
    // A patient added a moment ago must appear.
    staleTime: 0,
    gcTime: 0,
    placeholderData: keepPreviousData,
  });

  const noAccess = !canView || (query.error as { response?: { status?: number } } | null)?.response?.status === 403;
  const settled = asked === term;
  // Fresh: the rows are the successful answer to exactly the text in the box.
  // Only then can anybody be chosen.
  const fresh = !noAccess && settled && query.isSuccess && !query.isPlaceholderData;
  const failed = !noAccess && settled && query.isError;
  const rows = noAccess || failed ? [] : (query.data?.data ?? []);
  const total = query.data?.meta.total ?? 0;
  const marked = fresh ? rows.findIndex((p) => p.id === markedId) : -1;

  const listId = `${id}-listbox`;
  const activeId = marked >= 0 ? `${id}-option-${rows[marked].id}` : undefined;
  useEffect(() => {
    if (activeId) document.getElementById(activeId)?.scrollIntoView?.({ block: 'nearest' });
  }, [activeId]);

  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.nativeEvent.isComposing) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (!fresh || rows.length === 0) return;
      const step = e.key === 'ArrowDown' ? 1 : -1;
      const next = marked < 0 ? 0 : Math.min(rows.length - 1, Math.max(0, marked + step));
      setMarkedId(rows[next].id);
    } else if (e.key === 'Enter') {
      // Enter here never submits the form.
      e.preventDefault();
      if (!fresh) return;
      const pick = marked >= 0 ? rows[marked] : term && total === 1 ? rows[0] : undefined;
      if (pick) onPick(pick);
    } else if (e.key === 'Tab' && !failed) {
      // Back to the button first, so the browser moves on from the field. With
      // "Try again" showing, Tab goes to it instead.
      onTab();
    }
  };

  return (
    <>
      <input
        id={id}
        autoFocus
        role="combobox"
        aria-expanded
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={activeId}
        aria-labelledby={labelId}
        autoComplete="off"
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          setMarkedId(null);
        }}
        onKeyDown={onKeyDown}
        placeholder="Name, phone or Patient ID"
        className={inputClass}
      />
      {/* In the flow of a form, not floating: the drawer body scrolls and would cut it off. */}
      <div
        className={cn(
          'mt-1.5 overflow-hidden rounded-[10px] border border-line bg-card',
          floating && 'absolute inset-x-0 top-full z-20 shadow-card',
        )}
      >
        <ul id={listId} role="listbox" aria-labelledby={labelId} className={cn('max-h-64 overflow-y-auto', !fresh && 'opacity-50')}>
          {rows.map((p) => (
            <li
              key={p.id}
              id={`${id}-option-${p.id}`}
              role="option"
              aria-selected={p.id === markedId && fresh}
              aria-disabled={!fresh}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => fresh && onPick(p)}
              className={cn('cursor-pointer px-3 py-2 text-sm text-ink hover:bg-canvas', p.id === markedId && fresh && 'bg-grove-wash hover:bg-grove-wash')}
            >
              <span className="block break-words font-semibold">{patientName(p)}</span>
              <span className="block break-words text-xs text-muted">
                {[displayPhone(p.phone), caseId(p.display_number)].filter(Boolean).join(' · ')}
              </span>
            </li>
          ))}
        </ul>
        <div role="status" className="text-xs text-muted [&>p]:px-3 [&>p]:py-2">
          {noAccess ? (
            <p>You do not have access to patients. Ask your admin.</p>
          ) : failed ? (
            <p className="flex flex-wrap items-center gap-2">
              <span>Could not load patients.</span>
              <button
                type="button"
                onClick={() => {
                  document.getElementById(id)?.focus();
                  void query.refetch();
                }}
                className="cursor-pointer font-semibold text-grove hover:text-grove-hover max-md:min-h-10"
              >
                Try again
              </button>
            </p>
          ) : !fresh ? (
            <p>Searching…</p>
          ) : rows.length === 0 ? (
            <p>
              {term ? 'No patient found.' : 'No patients yet.'}
              {term && isShortNumber(text) ? ' For a phone number, type at least 7 digits.' : ''}
            </p>
          ) : total > rows.length ? (
            <p>
              Showing {rows.length} of {total}. Type to find others.
            </p>
          ) : null}
        </div>
      </div>
    </>
  );
}
