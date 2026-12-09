'use client';

import React, { useEffect, useRef, useState } from 'react';
import { Clock } from 'lucide-react';
import { Button, inputClass } from '../../components/ui/brand';
import { cn } from '../../lib/cn';

/*
 * A clock for choosing a time: the hour first, then the minute (steps of 5),
 * then AM or PM. It works with a finger (touch and drag on the dial), a mouse and
 * the keyboard (arrow keys on the dial, or type the hour and choose the minute).
 * The value is "HH:MM" on a 24 hour clock, or "" for no time.
 */

export type Half = 'am' | 'pm';

export interface ClockCopy {
  title: string;
  hint: string;
  hour: string;
  minute: string;
  am: string;
  pm: string;
  hourOption: (hour: number) => string;
  minuteOption: (minute: number) => string;
  set: string;
  cancel: string;
}

const STEP = 30; // degrees between two hours (and between two 5-minute marks)
const HOURS = [12, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11];
const MINUTES = [0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55];
const MINUTE_CHOICES = MINUTES;
const SIZE = 248;
const RADIUS = 98;
const pad = (n: number) => String(n).padStart(2, '0');

/** The hour (1 to 12) at an angle, clockwise from the top. */
export function angleToHour(angle: number): number {
  const index = Math.round((((angle % 360) + 360) % 360) / STEP) % 12;
  return HOURS[index];
}

/** The minute, in steps of 5, at an angle, clockwise from the top. */
export function angleToMinute(angle: number): number {
  return MINUTES[Math.round((((angle % 360) + 360) % 360) / STEP) % 12];
}

export function to24h(hour: number, half: Half): number {
  return (hour % 12) + (half === 'pm' ? 12 : 0);
}

/** "22:35" to "10:35 PM". */
export function formatTime12(value: string): string {
  const match = /^(\d{1,2}):(\d{2})/.exec(value);
  if (!match) return '';
  const hour = Number(match[1]);
  return `${hour % 12 || 12}:${match[2]} ${hour >= 12 ? 'PM' : 'AM'}`;
}

function parse(value: string): { hour: number | null; minute: number; half: Half } {
  const match = /^(\d{1,2}):(\d{2})/.exec(value);
  if (!match) return { hour: null, minute: 0, half: 'am' };
  const h = Number(match[1]);
  return { hour: h % 12 || 12, minute: Math.round(Number(match[2]) / 5) * 5 % 60, half: h >= 12 ? 'pm' : 'am' };
}

const place = (index: number) => {
  const a = (index * STEP * Math.PI) / 180;
  return { x: SIZE / 2 + RADIUS * Math.sin(a), y: SIZE / 2 - RADIUS * Math.cos(a) };
};

export interface ClockTimePickerProps {
  id: string;
  value: string;
  onChange: (value: string) => void;
  copy: ClockCopy;
  /** Shown on the button when there is no time, and on the button that clears it. */
  emptyLabel: string;
  /** The field's name; read out with the chosen time so a screen reader hears both. */
  label?: string;
  disabled?: boolean;
}

export function ClockTimePicker({ id, value, onChange, copy, emptyLabel, label, disabled }: ClockTimePickerProps) {
  const [open, setOpen] = useState(false);
  const [hour, setHour] = useState<number | null>(null);
  const [minute, setMinute] = useState(0);
  const [half, setHalf] = useState<Half>('am');
  const [mode, setMode] = useState<'hour' | 'minute'>('hour');
  const dial = useRef<HTMLDivElement>(null);
  const opener = useRef<HTMLButtonElement>(null);

  const show = () => {
    const now = parse(value);
    setHour(now.hour);
    setMinute(now.minute);
    setHalf(now.half);
    setMode('hour');
    setOpen(true);
  };

  const close = () => {
    setOpen(false);
    opener.current?.focus();
  };

  const confirm = () => {
    if (hour !== null) onChange(`${pad(to24h(hour, half))}:${pad(minute)}`);
    close();
  };

  const clear = () => {
    onChange('');
    close();
  };

  // The dial's current tab stop gets the focus when the clock opens and again when
  // it switches from hours to minutes (the button that had it is gone by then).
  useEffect(() => {
    if (!open) return;
    const active = document.activeElement;
    if (mode === 'hour' || !active || active === document.body || !dial.current?.contains(active)) {
      dial.current?.querySelector<HTMLElement>('[tabindex="0"]')?.focus();
    }
  }, [open, mode]);

  // Escape closes it wherever the focus is.
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      setOpen(false);
      opener.current?.focus();
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [open]);

  const index = mode === 'hour' ? (hour === null ? -1 : HOURS.indexOf(hour)) : MINUTES.indexOf(minute);
  const values = mode === 'hour' ? HOURS : MINUTES;

  const choose = (n: number, advance: boolean) => {
    if (mode === 'hour') {
      setHour(n);
      if (advance) setMode('minute');
    } else {
      setMinute(n);
    }
  };

  const fromPointer = (e: React.PointerEvent) => {
    const box = dial.current?.getBoundingClientRect();
    if (!box) return null;
    const angle = (Math.atan2(e.clientX - (box.left + box.width / 2), -(e.clientY - (box.top + box.height / 2))) * 180) / Math.PI;
    return mode === 'hour' ? angleToHour(angle) : angleToMinute(angle);
  };

  const onKeyDown = (e: React.KeyboardEvent, at: number) => {
    const move = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
    if (move === undefined) return;
    e.preventDefault();
    const next = (at + move + 12) % 12;
    choose(values[next], false);
    dial.current?.querySelectorAll<HTMLElement>('button')[next]?.focus();
  };

  const typedHour = (text: string) => {
    const digits = text.replace(/\D/g, '').slice(0, 2);
    const n = Number(digits);
    setHour(digits === '' ? null : n >= 1 && n <= 12 ? n : hour);
  };

  const half12 = (target: Half, label: string) => (
    <button
      type="button"
      aria-pressed={half === target}
      onClick={() => setHalf(target)}
      className={cn(
        'h-11 min-w-[56px] cursor-pointer rounded-[10px] border px-3 text-sm font-semibold transition-colors',
        half === target ? 'border-grove bg-grove-wash text-grove' : 'border-line bg-card text-ink-2 hover:bg-canvas',
      )}
    >
      {label}
    </button>
  );

  const shown = formatTime12(value);

  return (
    <>
      <button
        ref={opener}
        id={id}
        type="button"
        disabled={disabled}
        aria-haspopup="dialog"
        aria-label={label ? `${label}: ${shown || emptyLabel}` : undefined}
        onClick={show}
        className={cn(inputClass, 'flex items-center justify-between gap-2 text-left', !shown && 'text-muted')}
      >
        <span>{shown || emptyLabel}</span>
        <Clock className="h-4 w-4 shrink-0 text-muted" aria-hidden="true" />
      </button>

      {open && (
        <div
          className="fixed inset-0 z-50 flex items-end justify-center bg-black/40 sm:items-center"
          onMouseDown={(e) => e.target === e.currentTarget && close()}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label={copy.title}
            className="w-full max-w-sm space-y-4 rounded-t-2xl bg-card p-5 shadow-card sm:rounded-2xl"
          >
            <p className="text-xs text-muted">{copy.hint}</p>

            <div className="flex items-center justify-center gap-2">
              <input
                type="text"
                inputMode="numeric"
                autoComplete="off"
                aria-label={copy.hour}
                value={hour === null ? '' : String(hour)}
                onFocus={() => setMode('hour')}
                onChange={(e) => typedHour(e.target.value)}
                className="h-14 w-16 rounded-[10px] border border-line bg-canvas text-center text-2xl font-semibold text-ink"
              />
              <span className="text-2xl font-semibold text-ink" aria-hidden="true">
                :
              </span>
              <select
                aria-label={copy.minute}
                value={minute}
                onFocus={() => setMode('minute')}
                onChange={(e) => setMinute(Number(e.target.value))}
                className="h-14 w-[72px] rounded-[10px] border border-line bg-canvas text-center text-2xl font-semibold text-ink"
              >
                {MINUTE_CHOICES.map((m) => (
                  <option key={m} value={m}>
                    {pad(m)}
                  </option>
                ))}
              </select>
              <div className="ml-1 flex flex-col gap-1">
                {half12('am', copy.am)}
                {half12('pm', copy.pm)}
              </div>
            </div>

            <div
              ref={dial}
              data-testid="clock-dial"
              className="relative mx-auto touch-none select-none rounded-full bg-canvas"
              style={{ width: SIZE, height: SIZE }}
              onPointerDown={(e) => {
                const n = fromPointer(e);
                if (n === null) return;
                e.currentTarget.setPointerCapture?.(e.pointerId);
                choose(n, false);
              }}
              onPointerMove={(e) => {
                if (e.buttons === 0 && e.pointerType === 'mouse') return;
                if (!e.currentTarget.hasPointerCapture?.(e.pointerId)) return;
                const n = fromPointer(e);
                if (n !== null) choose(n, false);
              }}
              onPointerUp={(e) => {
                if (mode === 'hour' && hour !== null) setMode('minute');
                e.currentTarget.releasePointerCapture?.(e.pointerId);
              }}
            >
              {index >= 0 && (
                <svg className="pointer-events-none absolute inset-0" width={SIZE} height={SIZE} aria-hidden="true">
                  <line x1={SIZE / 2} y1={SIZE / 2} x2={place(index).x} y2={place(index).y} stroke="currentColor" strokeWidth="2" className="text-grove" />
                  <circle cx={SIZE / 2} cy={SIZE / 2} r="4" className="fill-grove" />
                </svg>
              )}
              {values.map((n, i) => {
                const { x, y } = place(i);
                const selected = i === index;
                return (
                  <button
                    key={n}
                    type="button"
                    aria-label={mode === 'hour' ? copy.hourOption(n) : copy.minuteOption(n)}
                    aria-pressed={selected}
                    tabIndex={selected || (index < 0 && i === 0) ? 0 : -1}
                    onKeyDown={(e) => onKeyDown(e, i)}
                    // A pointer already chose on press; a click with no pointer is the keyboard.
                    onClick={(e) => e.detail === 0 && choose(n, true)}
                    className={cn(
                      'absolute grid h-11 w-11 -translate-x-1/2 -translate-y-1/2 cursor-pointer place-items-center rounded-full text-sm font-semibold',
                      selected ? 'bg-grove text-white' : 'text-ink hover:bg-grove-wash',
                    )}
                    style={{ left: x, top: y }}
                  >
                    {mode === 'hour' ? n : pad(n)}
                  </button>
                );
              })}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2">
              <Button type="button" variant="ghost" onClick={clear}>
                {emptyLabel}
              </Button>
              <div className="flex gap-2">
                <Button type="button" variant="secondary" onClick={close}>
                  {copy.cancel}
                </Button>
                <Button type="button" onClick={confirm} disabled={hour === null}>
                  {copy.set}
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
