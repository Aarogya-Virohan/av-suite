'use client';

import React from 'react';
import { cn } from '../../../lib/cn';
import { TOOL_KEYS, type ToolKey, type ToolState, toolHint, toolLabel } from '../tools';

interface Props {
  value: ToolKey[];
  onChange: (next: ToolKey[]) => void;
  /** Clinic plan. A tool marked false is not shown at all (D5/D6). Unknown = shown (server checks). */
  available?: ToolState;
  role: string | null | undefined;
  disabled?: boolean;
}

/** The 3 tool checkboxes (BE-1). Order is fixed: Psychosocial, Exercise Library, Posture. */
export function ToolCheckboxes({ value, onChange, available, role, disabled }: Props) {
  return (
    <fieldset className="space-y-2" disabled={disabled}>
      <legend className="mb-1.5 text-[13px] font-semibold text-ink-2">Tool access</legend>
      {TOOL_KEYS.map((key) => {
        if (available?.[key] === false) return null;
        const checked = value.includes(key);
        const id = `tool-${key}`;
        return (
          <label
            key={key}
            htmlFor={id}
            className={cn(
              'flex items-start gap-3 rounded-xl border border-line bg-canvas p-3',
              !disabled ? 'cursor-pointer' : 'cursor-not-allowed opacity-60',
            )}
          >
            <input
              id={id}
              type="checkbox"
              checked={checked}
              disabled={disabled}
              onChange={(e) => onChange(e.target.checked ? [...value, key] : value.filter((k) => k !== key))}
              className="mt-0.5 h-4 w-4 accent-grove"
            />
            <span className="text-sm">
              <span className="font-semibold text-ink">
                {toolLabel(key)}
                {key === 'psycho-social-screening' && role === 'front_desk' && (
                  <span className="ml-1.5 text-xs font-medium text-muted">(assign only)</span>
                )}
              </span>
              <span className="block text-xs text-muted">{toolHint(key, role)}</span>
            </span>
          </label>
        );
      })}
    </fieldset>
  );
}
