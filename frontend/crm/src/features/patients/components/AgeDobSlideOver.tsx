'use client';

import React, { useEffect, useState } from 'react';
import { Loader2 } from 'lucide-react';
import { SlideOver } from '../../../components/ui/SlideOver';
import { Button, FieldLabel, inputClass } from '../../../components/ui/brand';
import { cn } from '../../../lib/cn';
import { ageDobBody, ageDobError, ageFieldFor, type AgeDobBody } from '../ageDob';

interface AgeDobSlideOverProps {
  isOpen: boolean;
  title: string;
  /** Who it is for, shown under the title. */
  subtitle?: string;
  /** What happens on confirm, for example "Convert to patient". */
  confirmLabel: string;
  saving: boolean;
  onClose: () => void;
  onConfirm: (body: AgeDobBody) => void;
}

/*
 * Asked when a new patient record is about to be made from a lead or a booking
 * request that has no age. Age or date of birth is required, same rule as
 * creating a patient (#87, CRM batch 2).
 */
export function AgeDobSlideOver({ isOpen, title, subtitle, confirmLabel, saving, onClose, onConfirm }: AgeDobSlideOverProps) {
  const [age, setAge] = useState('');
  const [dob, setDob] = useState('');
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (isOpen) {
      setAge('');
      setDob('');
      setError(null);
    }
  }, [isOpen]);

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const problem = ageDobError(age, dob);
    setError(problem);
    if (!problem) onConfirm(ageDobBody(age, dob));
  };

  return (
    <SlideOver isOpen={isOpen} onClose={onClose} title={title} subtitle={subtitle}>
      <form onSubmit={submit} className="space-y-4" noValidate>
        <p className="text-xs text-muted">A patient record needs the age or the date of birth. Enter either one.</p>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <FieldLabel htmlFor="agedob-age">Age (years)</FieldLabel>
            <input
              id="agedob-age"
              inputMode="numeric"
              value={age}
              onChange={(e) => {
                setAge(e.target.value);
                setError(null);
              }}
              className={cn(inputClass, error && 'border-danger')}
              placeholder="e.g. 34"
            />
          </div>
          <div>
            <FieldLabel htmlFor="agedob-dob">Date of birth</FieldLabel>
            <input
              id="agedob-dob"
              type="date"
              value={dob}
              onChange={(e) => {
                setDob(e.target.value);
                const filled = ageFieldFor(e.target.value);
                if (filled !== null) setAge(filled);
                setError(null);
              }}
              className={cn(inputClass, error && 'border-danger')}
            />
          </div>
        </div>
        {error && (
          <p role="alert" className="text-xs font-medium text-danger">
            {error}
          </p>
        )}
        <div className="flex items-center justify-end gap-3 border-t border-line pt-4">
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={saving}>
            {saving && <Loader2 className="h-4 w-4 animate-spin" />}
            <span>{confirmLabel}</span>
          </Button>
        </div>
      </form>
    </SlideOver>
  );
}
