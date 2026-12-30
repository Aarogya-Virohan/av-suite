'use client';

import React from 'react';
import { cn } from '../../../lib/cn';
import {
  SCREENING_ITEM,
  SCREENING_TOOL,
  type AccessChanges,
  type AccessItem,
  type AccessOptions,
  type Summary,
  type ToolContext,
  patientsHint,
  roleLabel,
  setChange,
  viewItem,
  visibleItems,
} from '../access';

interface Props {
  options: AccessOptions;
  changes: AccessChanges;
  onChange: (next: AccessChanges) => void;
  context: ToolContext;
  disabled?: boolean;
}

/** Access areas and additional permissions, one plain line each. */
export function AccessFields({ options, changes, onChange, context, disabled }: Props) {
  const group = (title: string, items: AccessItem[]) => (
    <fieldset className="space-y-2">
      <legend className="mb-1.5 text-[13px] font-semibold text-ink-2">{title}</legend>
      {visibleItems(items, context).map((item) => {
        const view = viewItem(item, changes, context);
        const hint = patientsHint(item, options, changes, context);
        const id = `access-${item.key}`;
        const off = disabled || view.locked;
        const isNewScreening = item.key === SCREENING_ITEM && !context.toolsBefore.includes(SCREENING_TOOL);
        return (
          <label
            key={item.key}
            htmlFor={id}
            className={cn('flex items-start gap-3 rounded-xl border border-line bg-canvas p-3', off ? 'cursor-default' : 'cursor-pointer')}
          >
            <input
              id={id}
              type="checkbox"
              checked={view.state === 'on'}
              ref={(el) => {
                if (el) el.indeterminate = view.state === 'partial';
              }}
              disabled={off}
              onChange={(e) => onChange(setChange(changes, item, e.target.checked, isNewScreening))}
              className="mt-0.5 h-4 w-4 accent-grove"
            />
            <span className="min-w-0 text-sm">
              <span className={cn('font-semibold', view.locked ? 'text-ink-2' : 'text-ink')}>{item.label}</span>
              {view.state === 'partial' && <span className="ml-1.5 text-xs font-medium text-muted">(partly on)</span>}
              <span className="block text-xs text-muted">{item.description}</span>
              {view.note && <span className="mt-0.5 block text-xs font-medium text-ink-2">{view.note}</span>}
              {hint && (
                <span data-testid={`needs-patients-${item.key}`} className="mt-1 block text-xs font-semibold text-warn">
                  {hint}
                </span>
              )}
            </span>
          </label>
        );
      })}
    </fieldset>
  );

  return (
    <div className="space-y-4">
      {group('Access areas', options.areas)}
      {group('Additional permissions', options.additional)}
    </div>
  );
}

/** The plain summary shown before saving. */
export function AccessSummary({ name, role, summary }: { name: string; role: string; summary: Summary }) {
  const line = (verb: string, items: string[]) => (
    <p className="text-sm text-ink">
      <span className="font-semibold">
        {name} ({roleLabel(role)}) {verb}:
      </span>{' '}
      {items.length ? items.join(', ') : 'nothing from this list'}
    </p>
  );
  return (
    <div data-testid="access-summary" className="space-y-1.5 rounded-xl border border-line bg-card p-3">
      {line('can', summary.can)}
      {line('cannot', summary.cannot)}
    </div>
  );
}
