'use client';

import React, { useId } from 'react';
import { Loader2, Plus, Trash2 } from 'lucide-react';
import { textareaClass } from '@/components/forms/ReasonActionSlideOver';
import { Button, FieldLabel, inputClass } from '@/components/ui/brand';
import { cn } from '@/lib/cn';
import { newPair, type Errors, type PairRow } from './forms';
import { removeItem } from './blocks';

/* Small form parts shared by the marketplace screens. Existing design tokens only. */

export const iconButtonClass =
  'grid h-10 w-10 shrink-0 cursor-pointer place-items-center rounded-[10px] border border-line bg-card text-ink-2 transition-colors hover:border-slate-300 disabled:cursor-not-allowed disabled:opacity-40';

export function FieldMessage({ id, error, hint }: { id?: string; error?: string; hint?: React.ReactNode }) {
  if (error) {
    return (
      <p id={id} role="alert" className="mt-1.5 text-xs font-medium text-danger">
        {error}
      </p>
    );
  }
  return hint ? (
    <p id={id} className="mt-1.5 text-xs text-muted">
      {hint}
    </p>
  ) : null;
}

interface TextFieldProps {
  label: string;
  value: string;
  onChange: (value: string) => void;
  error?: string;
  hint?: React.ReactNode;
  max?: number;
  rows?: number;
  inputMode?: 'numeric' | 'decimal' | 'url';
  placeholder?: string;
}

/** One line, or several with `rows`. */
export function TextField({ label, value, onChange, error, hint, max, rows, inputMode, placeholder }: TextFieldProps) {
  const id = useId();
  const shared = {
    id,
    value,
    maxLength: max,
    placeholder,
    'aria-invalid': !!error,
    'aria-describedby': error || hint ? `${id}-note` : undefined,
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => onChange(e.target.value),
  };
  return (
    <div>
      <FieldLabel htmlFor={id}>{label}</FieldLabel>
      {rows ? (
        <textarea {...shared} rows={rows} className={cn(textareaClass, error && 'border-danger')} />
      ) : (
        <input {...shared} type="text" inputMode={inputMode} className={cn(inputClass, error && 'border-danger')} />
      )}
      <FieldMessage id={`${id}-note`} error={error} hint={hint} />
    </div>
  );
}

export function SelectField({
  label,
  value,
  onChange,
  error,
  hint,
  children,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  error?: string;
  hint?: React.ReactNode;
  children: React.ReactNode;
}) {
  const id = useId();
  return (
    <div>
      <FieldLabel htmlFor={id}>{label}</FieldLabel>
      <select
        id={id}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        aria-invalid={!!error}
        aria-describedby={error || hint ? `${id}-note` : undefined}
        className={cn(inputClass, error && 'border-danger')}
      >
        {children}
      </select>
      <FieldMessage id={`${id}-note`} error={error} hint={hint} />
    </div>
  );
}

export function CheckField({ label, hint, checked, onChange }: { label: string; hint?: string; checked: boolean; onChange: (value: boolean) => void }) {
  return (
    <label className="flex min-h-10 cursor-pointer items-center gap-3 text-sm text-ink">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} className="h-5 w-5 shrink-0 accent-grove" />
      <span>
        <span className="font-semibold">{label}</span>
        {hint ? <span className="block text-xs text-muted">{hint}</span> : null}
      </span>
    </label>
  );
}

/** Repeating pairs: outcomes, detail rows, questions. */
export function PairRows({
  title,
  addLabel,
  name,
  firstLabel,
  secondLabel,
  firstMax,
  max,
  rows,
  errors,
  onChange,
}: {
  title: string;
  addLabel: string;
  /** Key in the errors map: "specs" gives "specs.0". */
  name: string;
  firstLabel: string;
  secondLabel: string;
  firstMax: number;
  max: number;
  rows: PairRow[];
  errors: Errors;
  onChange: (change: (rows: PairRow[]) => PairRow[]) => void;
}) {
  const edit = (key: string, patch: Partial<PairRow>) => onChange((all) => all.map((r) => (r.key === key ? { ...r, ...patch } : r)));
  return (
    <fieldset className="min-w-0 space-y-3">
      <legend className="mb-2 text-sm font-bold text-ink">{title}</legend>
      {rows.map((row, i) => (
        <div key={row.key} className="rounded-xl border border-line bg-canvas/60 p-3">
          <div className="flex items-start gap-3">
            <div className="min-w-0 flex-1 space-y-3">
              <TextField label={`${firstLabel} ${i + 1}`} value={row.first} max={firstMax} onChange={(first) => edit(row.key, { first })} />
              <TextField label={secondLabel} value={row.second} max={5000} rows={2} onChange={(second) => edit(row.key, { second })} />
            </div>
            <button type="button" className={cn(iconButtonClass, 'mt-[22px]')} aria-label={`Remove ${firstLabel.toLowerCase()} ${i + 1}`} onClick={() => onChange((all) => removeItem(all, row.key))}>
              <Trash2 className="h-4 w-4" />
            </button>
          </div>
          <FieldMessage error={errors[`${name}.${i}`]} />
        </div>
      ))}
      <Button type="button" variant="secondary" disabled={rows.length >= max} onClick={() => onChange((all) => [...all, newPair()])}>
        <Plus className="h-4 w-4" />
        {addLabel}
      </Button>
    </fieldset>
  );
}

export function GeneralMessage({ children }: { children: React.ReactNode }) {
  return children ? (
    <p role="alert" className="rounded-[10px] border border-danger/20 bg-danger-wash px-3 py-2.5 text-xs font-medium text-danger">
      {children}
    </p>
  ) : null;
}

/** Form frame inside a slide-over. Without `canEdit` everything is visible and nothing can be changed. */
export function PanelForm({
  canEdit,
  busy,
  saving,
  message,
  submitLabel = 'Save',
  onSubmit,
  onClose,
  extra,
  children,
}: {
  canEdit: boolean;
  /** An upload is running: saving waits for it. */
  busy?: boolean;
  saving: boolean;
  message: string | null;
  submitLabel?: string;
  onSubmit: () => void;
  onClose: () => void;
  extra?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <form
      noValidate
      className="space-y-5"
      onSubmit={(e) => {
        e.preventDefault();
        if (canEdit && !busy && !saving) onSubmit();
      }}
    >
      <fieldset disabled={!canEdit || saving} className="min-w-0 space-y-5">
        {children}
      </fieldset>
      <GeneralMessage>{message}</GeneralMessage>
      {canEdit ? extra : null}
      <div className="flex justify-end gap-2.5 border-t border-line pt-5">
        <Button type="button" variant="secondary" onClick={onClose} disabled={saving}>
          {canEdit ? 'Cancel' : 'Close'}
        </Button>
        {canEdit ? (
          <Button type="submit" disabled={saving || busy}>
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            {busy ? 'Picture is uploading' : submitLabel}
          </Button>
        ) : null}
      </div>
    </form>
  );
}
