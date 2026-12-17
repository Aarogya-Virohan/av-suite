'use client';

/*
 * The language menu of the patient pages: one small button with the current
 * language's own name, and a list of every offered language by its own name.
 * (The same file lives in frontend/psychosocial and frontend/crm; a backend
 * test keeps the two copies identical.) It reads the languages from the
 * registry, so a new language appears here without a code change, and it
 * follows the page direction (the list opens from the end edge).
 */
import { useEffect, useId, useRef, useState } from 'react';
import { Check, ChevronDown, Globe } from 'lucide-react';
import { languageInfo, offeredLanguages, useI18nRevision } from './runtime';

export function LanguageMenu({
  lang,
  onChange,
  label,
}: {
  lang: string;
  onChange: (code: string) => void;
  /** Accessible name of the menu, in the page language. */
  label: string;
}) {
  useI18nRevision();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const listId = useId();
  const languages = offeredLanguages();
  const current = languageInfo(lang) ?? languages[0];

  useEffect(() => {
    if (!open) return;
    const onPointer = (e: PointerEvent) => {
      if (root.current && !root.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen(false);
        button.current?.focus();
      }
    };
    document.addEventListener('pointerdown', onPointer);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('pointerdown', onPointer);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  if (languages.length < 2) return null;

  return (
    <div ref={root} className="relative shrink-0">
      <button
        ref={button}
        type="button"
        aria-label={label}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listId}
        onClick={() => setOpen((o) => !o)}
        className="inline-flex min-h-10 min-w-10 cursor-pointer items-center gap-1.5 rounded-full border border-line bg-card px-3 text-sm font-semibold text-ink-2 transition-colors hover:bg-slate-100"
      >
        <Globe className="h-4 w-4 shrink-0" aria-hidden="true" />
        <span lang={current.code} dir={current.direction} className="max-w-[7.5rem] truncate">
          {current.name}
        </span>
        <ChevronDown className={`h-4 w-4 shrink-0 transition-transform ${open ? 'rotate-180' : ''}`} aria-hidden="true" />
      </button>
      {open ? (
        <ul
          id={listId}
          role="listbox"
          aria-label={label}
          className="absolute end-0 top-full z-50 mt-2 max-h-[min(24rem,70dvh)] w-56 max-w-[calc(100vw-2rem)] overflow-y-auto rounded-2xl border border-line bg-card p-1 shadow-hero"
        >
          {languages.map((l) => (
            <li key={l.code} role="presentation">
              <button
                type="button"
                role="option"
                lang={l.code}
                dir={l.direction}
                aria-selected={l.code === current.code}
                onClick={() => {
                  setOpen(false);
                  button.current?.focus();
                  if (l.code !== current.code) onChange(l.code);
                }}
                className={`flex min-h-11 w-full cursor-pointer items-center justify-between gap-3 rounded-xl px-3 text-start text-[15px] transition-colors hover:bg-slate-100 ${
                  l.code === current.code ? 'font-semibold text-grove' : 'text-ink'
                }`}
              >
                <span className="truncate">{l.name}</span>
                {l.code === current.code ? <Check className="h-4 w-4 shrink-0" aria-hidden="true" /> : null}
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
