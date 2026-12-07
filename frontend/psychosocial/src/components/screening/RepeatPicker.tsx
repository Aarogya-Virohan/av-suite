'use client';

import { cn } from '@/lib/cn';
import { formatDate } from '@/lib/format';
import { addDays, addMonths, gapDays, intervalWords, monthChoices, repeatDateProblem, repeatOptionsWith } from '@/lib/schedule';
import { FieldLabel, inputClass } from '@/components/ui/brand';

const QUICK = [2, 4, 26];

function Choice({ label, checked, onSelect, name }: { label: string; checked: boolean; onSelect: () => void; name: string }) {
  return (
    <label
      className={cn(
        'flex min-h-11 cursor-pointer items-center justify-center rounded-[10px] border px-3 py-2 text-center text-sm font-semibold transition-colors focus-within:ring-2 focus-within:ring-grove/40',
        checked ? 'border-grove bg-grove-wash text-ink' : 'border-line bg-card text-ink-2 hover:border-slate-300',
      )}
    >
      <input type="radio" name={name} className="sr-only" checked={checked} onChange={onSelect} />
      {label}
    </label>
  );
}

/**
 * The Repeat field on the send form: just once, a quick choice, or a month /
 * date the clinic picks (up to 12 months ahead).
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
  // A clinic default outside the quick choices still shows as its own choice.
  const options = repeatOptionsWith(weeks).filter((o) => o.weeks === null || QUICK.includes(o.weeks) || o.weeks === weeks);
  const dateOk = value === 'date' && repeatDateProblem(date, today) === null;

  return (
    <fieldset aria-describedby="repeat-note">
      <legend className="mb-2 text-xs font-semibold text-ink-2">Repeat</legend>
      <div className="grid grid-cols-2 gap-2">
        {options.map((o) => (
          <Choice
            key={o.label}
            name="repeat"
            label={o.label}
            checked={value === (o.weeks === null ? '' : String(o.weeks))}
            onSelect={() => onChange(o.weeks === null ? '' : String(o.weeks))}
          />
        ))}
        <Choice name="repeat" label="Pick a month or date" checked={value === 'date'} onSelect={() => onChange('date')} />
      </div>

      {value === 'date' ? (
        <div className="mt-3 space-y-3 rounded-xl border border-line bg-canvas/60 p-3">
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

      <div id="repeat-note" aria-live="polite">
        {defaultHint ? <p className="mt-2 text-xs font-semibold text-ink-2">{defaultHint}</p> : null}
        {dateOk ? (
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
