'use client';

import { useEffect, useRef, useState } from 'react';
import { Calendar, ChevronDown, Repeat, Send } from 'lucide-react';
import { cn } from '@/lib/cn';
import { formatDate } from '@/lib/format';
import { addDays, addMonths, gapDays, intervalWords, monthChoices, repeatDateProblem, repeatOptionsWith } from '@/lib/schedule';
import { FieldLabel, inputClass } from '@/components/ui/brand';

const QUICK = [2, 4, 26];
const DEFAULT_GAP = '4';

const chipBase =
  'flex min-h-11 cursor-pointer items-center justify-center gap-2 rounded-[10px] border px-3 py-2 text-center text-sm font-semibold leading-snug transition-colors has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-grove/40';
// Selecting changes colours only (border, background, text), never size, weight or padding.
const chipState = (on: boolean) => (on ? 'border-grove bg-grove-wash text-ink' : 'border-line bg-card text-ink-2 hover:border-slate-300');

/** "Every 4 weeks" as two fixed lines: "Every" / "4 weeks". The space keeps the accessible name whole. */
function TwoLines({ label }: { label: string }) {
  const at = label.indexOf(' ');
  if (at < 0) return <span className="whitespace-nowrap">{label}</span>;
  return (
    <span className="flex flex-col items-center leading-tight">
      <span className="whitespace-nowrap">{label.slice(0, at)}</span>{' '}
      <span className="whitespace-nowrap">{label.slice(at + 1)}</span>
    </span>
  );
}

function Choice({
  checked,
  onSelect,
  icon,
  children,
}: {
  checked: boolean;
  onSelect: () => void;
  icon?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <label className={cn(chipBase, chipState(checked))}>
      <input type="radio" name="repeat" className="sr-only" checked={checked} onChange={onSelect} />
      {icon}
      {children}
    </label>
  );
}

/**
 * The Repeat field on the send form. Row 1: Just once or Repeat. Repeat shows
 * a fixed gap (every 2 / 4 weeks, 6 months) or "Choose a date". A chosen date
 * also repeats afterwards, at the gap from today to that date, until stopped.
 * Just once, the gaps and Choose a date are ONE radio group (name "repeat").
 * Repeat is a button, not a radio, so the group has exactly one checked radio.
 * The calendar opens and closes from the "Choose a date" row or its chevron;
 * no Escape shortcut here, Escape belongs to the drawer.
 */
export function RepeatPicker({
  value,
  onChange,
  date,
  onDateChange,
  today,
  defaultHint,
}: {
  /** '' = just once, a number of weeks, or 'date'. */
  value: string;
  onChange: (value: string) => void;
  date: string;
  onDateChange: (date: string) => void;
  today: string;
  defaultHint: string | null;
}) {
  const weeks = value && value !== 'date' ? Number(value) : null;
  const repeatOn = value !== '';
  const dateChosen = value === 'date';
  // Whether the calendar is shown is screen state only, separate from the value.
  const [calendarOpen, setCalendarOpen] = useState(false);
  const shown = dateChosen && calendarOpen;

  // The last fixed gap used in this form: what "Repeat" selects next time.
  const lastGap = useRef(DEFAULT_GAP);
  useEffect(() => {
    if (weeks) lastGap.current = String(weeks);
  }, [weeks]);

  // A clinic default outside the quick gaps gets its own chip, and keeps it
  // while the form is open so the row does not change shape under a tap.
  const [extra, setExtra] = useState<number | null>(null);
  if (weeks && !QUICK.includes(weeks) && weeks !== extra) setExtra(weeks);
  const gaps = repeatOptionsWith(extra).filter((o) => o.weeks !== null && (QUICK.includes(o.weeks) || o.weeks === extra));

  const dateOk = dateChosen && repeatDateProblem(date, today) === null;

  const openCalendar = () => {
    if (!dateChosen) onChange('date');
    setCalendarOpen(true);
  };
  // Closed with a valid date: the date stays chosen. Without one, back to the
  // last gap, so the form is never left on "Please choose a date." out of sight.
  const closeCalendar = () => {
    setCalendarOpen(false);
    if (repeatDateProblem(date, today) !== null) onChange(lastGap.current);
  };
  const pickGap = (w: number | null) => {
    setCalendarOpen(false);
    onChange(String(w));
  };

  return (
    <fieldset aria-describedby="repeat-note">
      <legend className="mb-2 text-xs font-semibold text-ink-2">Repeat</legend>

      <div className="grid grid-cols-2 gap-2">
        <Choice
          checked={value === ''}
          onSelect={() => {
            setCalendarOpen(false);
            onChange('');
          }}
          icon={<Send aria-hidden className="size-4 shrink-0" />}
        >
          <span className="whitespace-nowrap">Just once</span>
        </Choice>
        <button
          type="button"
          aria-expanded={repeatOn}
          aria-controls="repeat-options"
          onClick={() => {
            if (!repeatOn) onChange(lastGap.current);
          }}
          className={cn(chipBase, chipState(repeatOn), 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-grove/40')}
        >
          <Repeat aria-hidden className="size-4 shrink-0" />
          <span className="whitespace-nowrap">Repeat</span>
        </button>
      </div>

      {repeatOn ? (
        <div id="repeat-options" className="mt-3 space-y-3">
          <div>
            <p className="mb-2 text-xs font-semibold text-ink-2">After a fixed gap</p>
            <div className={cn('grid gap-2', gaps.length > 3 ? 'grid-cols-2' : 'grid-cols-3')}>
              {gaps.map((o) => (
                <Choice key={o.label} checked={value === String(o.weeks)} onSelect={() => pickGap(o.weeks)}>
                  <TwoLines label={o.label} />
                </Choice>
              ))}
            </div>
          </div>

          <div className="flex items-center gap-3 text-xs font-semibold text-muted" aria-hidden>
            <span className="h-px flex-1 bg-line" />
            or
            <span className="h-px flex-1 bg-line" />
          </div>

          <div
            className={cn(
              'flex min-h-14 w-full items-stretch rounded-[10px] border transition-colors has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-grove/40',
              chipState(dateChosen),
            )}
          >
            <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-3 py-2 pl-3 text-left">
              <input
                type="radio"
                name="repeat"
                className="sr-only"
                checked={dateChosen}
                // Not chosen yet: onChange chooses the date and opens the calendar.
                onChange={openCalendar}
                // Already chosen: a tap on the row opens or closes it. The click
                // sees the value from before the tap, so one tap acts once.
                onClick={() => {
                  if (dateChosen) (shown ? closeCalendar : openCalendar)();
                }}
                aria-labelledby="repeat-date-title"
                aria-describedby="repeat-date-sub"
              />
              <Calendar aria-hidden className="size-5 shrink-0 text-grove" />
              <span className="min-w-0 flex-1">
                <span id="repeat-date-title" className="block text-sm font-semibold text-ink">
                  Choose a date
                </span>
                <span id="repeat-date-sub" className="block text-xs font-normal text-muted">
                  {dateOk ? formatDate(date) : 'Pick the next date from the calendar'}
                </span>
              </span>
            </label>
            <button
              type="button"
              aria-expanded={shown}
              aria-controls="repeat-calendar"
              aria-label={shown ? 'Hide calendar' : 'Show calendar'}
              onClick={shown ? closeCalendar : openCalendar}
              className="grid w-11 shrink-0 cursor-pointer place-items-center rounded-r-[10px] text-muted focus-visible:outline-none"
            >
              <ChevronDown aria-hidden className={cn('size-4 transition-transform', !shown && '-rotate-90')} />
            </button>
          </div>

          {shown ? (
            <div id="repeat-calendar" className="space-y-3 rounded-xl border border-line bg-canvas/60 p-3">
              <div role="group" aria-label="Month" className="grid grid-cols-3 gap-2 sm:grid-cols-4">
                {monthChoices(today).map((m) => {
                  const on = date.slice(0, 7) === m.value.slice(0, 7);
                  return (
                    <button
                      key={m.value}
                      type="button"
                      aria-pressed={on}
                      onClick={() => onDateChange(m.value)}
                      className={cn(
                        'min-h-11 cursor-pointer rounded-[10px] border px-2 text-sm font-semibold transition-colors',
                        on ? 'border-grove bg-grove text-white' : 'border-line bg-card text-ink-2 hover:border-slate-300',
                      )}
                    >
                      {m.label}
                    </button>
                  );
                })}
              </div>
              <div>
                <FieldLabel htmlFor="repeat-date">Date</FieldLabel>
                <input
                  id="repeat-date"
                  type="date"
                  className={inputClass}
                  value={date}
                  min={addDays(today, 1)}
                  max={addMonths(today, 12)}
                  onChange={(e) => onDateChange(e.target.value)}
                />
              </div>
            </div>
          ) : null}
        </div>
      ) : null}

      <div id="repeat-note" aria-live="polite">
        {defaultHint ? <p className="mt-2 text-xs font-semibold text-ink-2">{defaultHint}</p> : null}
        {dateChosen && !dateOk ? (
          <p className="mt-2 text-xs font-semibold text-ink-2">Choose a date to see when it is due again.</p>
        ) : dateOk ? (
          <p className="mt-2 text-xs font-semibold text-ink-2">
            Due again on {formatDate(date)}, then {intervalWords(gapDays(date, today))} until you stop it.
          </p>
        ) : weeks ? (
          <p className="mt-2 text-xs font-semibold text-ink-2">
            Repeats {intervalWords(weeks * 7)} after the patient answers, until you stop it.
          </p>
        ) : null}
        <p className="mt-1.5 text-xs text-muted">
          A repeat never sends anything by itself. When it is due again, the patient shows in the Due list and you
          send the link as usual.
        </p>
      </div>
    </fieldset>
  );
}
