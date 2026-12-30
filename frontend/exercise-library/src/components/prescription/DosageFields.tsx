import React, { useState } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";
import { PrescriptionItem } from "@/types/exercise";
import { QuickPicks, addPhrase } from "./QuickPicks";

interface DosageFieldsProps {
  item: PrescriptionItem;
  onChange: (updatedItem: PrescriptionItem) => void;
  noteSuggestions: string[];
}

/*
 * "Daily" is the backend's and the library's default, so it has to be an
 * option; before, the select had no "Daily" and showed blank for every new
 * row. A saved value outside the list (older data) is kept and shown.
 */
const FREQUENCIES = ["Daily", "Twice daily", "3 times daily", "Every other day", "As needed", "Once daily"];

const fieldBase =
  "w-full rounded-[10px] border border-line bg-card px-2.5 text-sm font-semibold text-ink transition-colors focus:border-grove focus:outline-none focus:ring-2 focus:ring-grove/15";

const stepButton =
  "grid w-[40px] shrink-0 cursor-pointer place-items-center border-line-soft bg-canvas/70 text-ink-2 hover:bg-grove-wash hover:text-grove disabled:cursor-default disabled:opacity-35";

/**
 * Number input that lets the user clear and retype (the value is clamped
 * when the field loses focus), with up and down buttons beside it (founders,
 * 23 Oct: "small drop down and drop up meter along with direct writing").
 * The keyboard arrow keys do the same.
 */
function NumberField({
  label,
  value,
  min,
  max,
  suffix,
  onCommit,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  suffix?: string;
  onCommit: (v: number) => void;
}) {
  const [draft, setDraft] = useState(String(value));
  const [shown, setShown] = useState(value);
  // Follow outside changes (arrow keys, a loaded prescription) without an effect.
  if (value !== shown) {
    setShown(value);
    setDraft(String(value));
  }

  const step = (delta: number) => {
    const base = parseInt(draft, 10);
    const from = Number.isNaN(base) ? value : base;
    const next = Math.min(Math.max(from + delta, min), max);
    setDraft(String(next));
    if (next !== value) onCommit(next);
  };

  const commit = () => {
    const parsed = parseInt(draft, 10);
    const next = Number.isNaN(parsed) ? value : Math.min(Math.max(parsed, min), max);
    setDraft(String(next));
    if (next !== value) onCommit(next);
  };

  // No <label> around it: a tap on the word would press the first button.
  return (
    <div>
      <span className="mb-1 block text-[11px] font-bold uppercase tracking-wide text-muted-foreground">
        {label}
      </span>
      {/* The number stands between the two buttons, so they are never tapped by mistake (EL-03). */}
      <span className="flex h-11 w-full overflow-hidden rounded-[10px] border border-line bg-card transition-colors focus-within:border-grove focus-within:ring-2 focus-within:ring-grove/15">
        <button
          type="button"
          tabIndex={-1}
          aria-label={`Decrease ${label}`}
          disabled={value <= min}
          onMouseDown={(e) => e.preventDefault()}
          onClick={() => step(-1)}
          className={`${stepButton} border-r`}
        >
          <ChevronDown className="h-4 w-4" strokeWidth={2.5} />
        </button>
        <span className="flex min-w-0 flex-1 items-center justify-center">
          <input
            type="text"
            inputMode="numeric"
            pattern="[0-9]*"
            aria-label={label}
            value={draft}
            onChange={(e) => {
              const v = e.target.value.replace(/\D/g, "").slice(0, 3);
              setDraft(v);
              const n = parseInt(v, 10);
              if (!Number.isNaN(n) && n >= min && n <= max) onCommit(n);
            }}
            onBlur={commit}
            onKeyDown={(e) => {
              if (e.key === "Enter") (e.target as HTMLInputElement).blur();
              if (e.key === "ArrowUp" || e.key === "ArrowDown") {
                e.preventDefault();
                step(e.key === "ArrowUp" ? 1 : -1);
              }
            }}
            className="h-full w-full min-w-0 flex-1 bg-transparent text-center text-sm font-semibold text-ink focus:outline-none"
          />
          {suffix && <span className="pointer-events-none shrink-0 pr-1.5 text-xs text-muted-foreground">{suffix}</span>}
        </span>
        <button
          type="button"
          tabIndex={-1}
          aria-label={`Increase ${label}`}
          disabled={value >= max}
          onMouseDown={(e) => e.preventDefault()}
          onClick={() => step(1)}
          className={`${stepButton} border-l`}
        >
          <ChevronUp className="h-4 w-4" strokeWidth={2.5} />
        </button>
      </span>
    </div>
  );
}

export function DosageFields({ item, onChange, noteSuggestions }: DosageFieldsProps) {
  const update = (patch: Partial<PrescriptionItem>) => onChange({ ...item, ...patch });
  const options = FREQUENCIES.includes(item.frequency) ? FREQUENCIES : [item.frequency, ...FREQUENCIES];

  return (
    <div className="@container mt-3 space-y-3">
      <div className="grid grid-cols-2 gap-2 @xl:grid-cols-[1fr_1fr_1fr_1.3fr]">
        <NumberField label="Sets" value={item.sets} min={1} max={20} onCommit={(v) => update({ sets: v })} />
        <NumberField label="Reps" value={item.reps} min={1} max={200} onCommit={(v) => update({ reps: v })} />
        <NumberField label="Hold" value={item.hold} min={0} max={600} suffix="s" onCommit={(v) => update({ hold: v })} />
        <label className="block min-w-0">
          <span className="mb-1 block text-[11px] font-bold uppercase tracking-wide text-muted-foreground">
            Frequency
          </span>
          <select
            value={item.frequency}
            onChange={(e) => update({ frequency: e.target.value })}
            className={`${fieldBase} h-11 cursor-pointer appearance-none bg-[url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 24 24' fill='none' stroke='%235d6380' stroke-width='2.5'%3E%3Cpath d='m6 9 6 6 6-6'/%3E%3C/svg%3E")] bg-[length:12px] bg-[right_10px_center] bg-no-repeat pr-8`}
          >
            {options.map((f) => (
              <option key={f} value={f}>
                {f}
              </option>
            ))}
          </select>
        </label>
      </div>
      <input
        type="text"
        aria-label="Note for the patient"
        placeholder="Note for the patient (optional), e.g. stop if pain increases"
        value={item.note || ""}
        maxLength={500}
        onChange={(e) => update({ note: e.target.value })}
        className="h-10 w-full rounded-[10px] border border-line bg-canvas/60 px-3 text-[13px] text-ink placeholder:text-[#8a8fa6] transition-colors focus:border-grove focus:bg-card focus:outline-none focus:ring-2 focus:ring-grove/15"
      />
      <QuickPicks
        label="Quick notes"
        options={noteSuggestions}
        current={item.note || ""}
        onPick={(phrase) => update({ note: addPhrase(item.note || "", phrase, ", ", 500) })}
        singleLine
      />
    </div>
  );
}
