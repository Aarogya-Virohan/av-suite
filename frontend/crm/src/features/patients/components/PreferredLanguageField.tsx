'use client';

import React from 'react';
import { useController, type Control } from 'react-hook-form';
import type { PatientFormValues } from '../../../lib/schemas';
import { FieldLabel, inputClass } from '../../../components/ui/brand';
import { offeredLanguages, staffLanguageName, useStaffLanguageNames } from '../../../lib/i18n';

/*
 * The language of this patient's PDFs, WhatsApp text and screener link. The
 * list is the one the backend offers (the language registry), not a list kept
 * here. Empty means English.
 */
export function PreferredLanguageField({ control, idPrefix }: { control: Control<PatientFormValues>; idPrefix: string }) {
  useStaffLanguageNames();
  const { field } = useController({ control, name: 'preferred_language' });
  const value = field.value ?? '';
  const offered = offeredLanguages();
  // A saved language that is not offered right now stays visible, so an edit never drops it.
  const missing = value && !offered.some((l) => l.code === value);
  return (
    <div>
      <FieldLabel htmlFor={`${idPrefix}-language`}>Preferred language</FieldLabel>
      <select
        id={`${idPrefix}-language`}
        value={value}
        onBlur={field.onBlur}
        onChange={(e) => field.onChange(e.target.value || null)}
        className={inputClass}
      >
        <option value="">Not set (English)</option>
        {missing && <option value={value}>{staffLanguageName(value) ?? value}</option>}
        {offered.map((l) => (
          <option key={l.code} value={l.code}>
            {l.english_name}
          </option>
        ))}
      </select>
    </div>
  );
}
