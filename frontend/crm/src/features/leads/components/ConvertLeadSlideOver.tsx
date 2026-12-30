'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { Loader2 } from 'lucide-react';
import { SlideOver } from '../../../components/ui/SlideOver';
import { Button, FieldLabel, inputClass } from '../../../components/ui/brand';
import { cn } from '../../../lib/cn';
import { patientFormSchema } from '../../../lib/schemas';
import { displayPhone } from '../../../lib/phone';
import { formatPatientNumber } from '../../../lib/patientNumber';
import { hasCapability } from '../../../config/permissions';
import { useAuthStore } from '../../../store';
import type { Lead } from '../../../types/api';
import { ageDobBody, ageDobError, ageFieldFor } from '../../patients/ageDob';
import { usePatientsWithPhone, type ConvertLeadBody } from '../api';
import { leadSourceLabel, splitLeadName } from '../leadView';

interface ConvertLeadSlideOverProps {
  lead: Lead;
  saving: boolean;
  onClose: () => void;
  onConfirm: (body: ConvertLeadBody) => void;
}

const errorText = 'mt-1.5 text-xs font-medium text-danger';
const HINT_NAMES = 3;

/** The rule of the Add Patient form for one name field, or null when the text is fine. */
export function patientNameError(field: 'first_name' | 'last_name', value: string): string | null {
  // Many people have one name only. The server takes an empty last name, and a
  // lead like that could always be converted, so it is not asked for here.
  if (field === 'last_name' && !value.trim()) return null;
  if (value.trim().length > 100) return 'The name can have at most 100 letters';
  const result = patientFormSchema.shape[field].safeParse(value.trim());
  return result.success ? null : result.error.issues[0].message;
}

/*
 * A lead becomes a patient. The patient needs a name in English letters and an
 * age or a date of birth (#87, CRM batch 2). A lead may have any name, so the
 * name is shown here and can be corrected: a patient with, for example, a
 * bracket in the name could not be opened again.
 */
export function ConvertLeadSlideOver({ lead, saving, onClose, onConfirm }: ConvertLeadSlideOverProps) {
  const [first, setFirst] = useState(() => splitLeadName(lead.name).first);
  const [last, setLast] = useState(() => splitLeadName(lead.name).last);
  const [age, setAge] = useState('');
  const [dob, setDob] = useState('');
  // The first and last name are checked at once, so a name that has to be corrected is seen when the window opens.
  const firstError = patientNameError('first_name', first);
  const lastError = patientNameError('last_name', last);
  const [ageError, setAgeError] = useState<string | null>(null);

  const { data: samePhone = [] } = usePatientsWithPhone(lead.phone, hasCapability('patients.view'));
  const clinic = useAuthStore((s) => s.clinic);

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const problem = ageDobError(age, dob);
    setAgeError(problem);
    if (problem || firstError || lastError) return;
    onConfirm({ first_name: first.trim(), last_name: last.trim(), ...ageDobBody(age, dob) });
  };

  const kept = [
    { label: 'Source', value: leadSourceLabel(lead.source), note: 'Goes to the patient as referral source.' },
    { label: 'Email', value: lead.email, note: 'Stays on the lead.' },
    { label: 'Notes', value: lead.notes, note: 'Stay on the lead.' },
  ].filter((k) => k.value?.trim());

  return (
    <SlideOver isOpen onClose={onClose} title="Convert to patient" subtitle={lead.name}>
      <form onSubmit={submit} className="space-y-4" noValidate>
        {samePhone.length > 0 && (
          <div role="status" className="space-y-1.5 rounded-xl border border-warn/25 bg-warn-wash p-3 text-sm text-ink">
            <p>
              {displayPhone(lead.phone)} already belongs to {samePhone.length === 1 ? 'a patient' : `${samePhone.length} patients`}:
            </p>
            <ul className="space-y-1">
              {samePhone.slice(0, HINT_NAMES).map((p) => (
                <li key={p.id}>
                  <Link href={`/patients/${p.id}`} className="inline-flex items-center py-0.5 font-semibold text-grove underline max-md:min-h-10">
                    {`${p.first_name} ${p.last_name}`.trim()}
                  </Link>{' '}
                  <span className="text-xs text-muted">{formatPatientNumber(p.display_number, clinic?.name, clinic?.code)}</span>
                </li>
              ))}
              {samePhone.length > HINT_NAMES && <li className="text-xs text-muted">and {samePhone.length - HINT_NAMES} more</li>}
            </ul>
            <p className="text-xs text-ink-2">Families often share a number. If it is another person, go on.</p>
          </div>
        )}

        <div className="grid grid-cols-1 gap-3 min-[400px]:grid-cols-2">
          <div>
            <FieldLabel htmlFor="convert-first">First name *</FieldLabel>
            <input
              id="convert-first"
              value={first}
              onChange={(e) => setFirst(e.target.value)}
              aria-invalid={!!firstError}
              className={cn(inputClass, firstError && 'border-danger')}
            />
            {firstError && <p role="alert" className={errorText}>{firstError}</p>}
          </div>
          <div>
            <FieldLabel htmlFor="convert-last">Last name</FieldLabel>
            <input
              id="convert-last"
              value={last}
              onChange={(e) => setLast(e.target.value)}
              aria-invalid={!!lastError}
              className={cn(inputClass, lastError && 'border-danger')}
            />
            {lastError && <p role="alert" className={errorText}>{lastError}</p>}
          </div>
        </div>
        {(firstError || lastError) && (
          <p className="text-xs text-muted">Letters, numbers, spaces, hyphens, apostrophes and full stops are possible.</p>
        )}

        <p className="text-xs text-muted">A patient record needs the age or the date of birth. Enter either one.</p>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <FieldLabel htmlFor="convert-age">Age (years)</FieldLabel>
            <input
              id="convert-age"
              inputMode="numeric"
              value={age}
              onChange={(e) => {
                setAge(e.target.value);
                setAgeError(null);
              }}
              className={cn(inputClass, ageError && 'border-danger')}
              placeholder="e.g. 34"
            />
          </div>
          <div>
            <FieldLabel htmlFor="convert-dob">Date of birth</FieldLabel>
            <input
              id="convert-dob"
              type="date"
              value={dob}
              onChange={(e) => {
                setDob(e.target.value);
                const filled = ageFieldFor(e.target.value);
                if (filled !== null) setAge(filled);
                setAgeError(null);
              }}
              className={cn(inputClass, ageError && 'border-danger')}
            />
          </div>
        </div>
        {ageError && (
          <p role="alert" className="text-xs font-medium text-danger">
            {ageError}
          </p>
        )}

        {kept.length > 0 && (
          <div className="rounded-xl bg-canvas p-3">
            <h3 className="mb-1.5 text-xs font-bold text-ink-2">From the lead</h3>
            <dl className="space-y-2 text-sm">
              {kept.map((k) => (
                <div key={k.label}>
                  <dt className="text-xs text-muted">
                    <span className="font-semibold text-ink-2">{k.label}</span> · {k.note}
                  </dt>
                  <dd className="max-h-40 overflow-y-auto whitespace-pre-wrap text-ink [overflow-wrap:anywhere]">{k.value}</dd>
                </div>
              ))}
            </dl>
          </div>
        )}

        <div className="flex items-center justify-end gap-3 border-t border-line pt-4">
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={saving}>
            {saving && <Loader2 className="h-4 w-4 animate-spin" />}
            <span>{samePhone.length > 0 ? 'Convert anyway' : 'Convert to patient'}</span>
          </Button>
        </div>
      </form>
    </SlideOver>
  );
}
