'use client';

import React from 'react';
import { Check } from 'lucide-react';
import { cn } from '../../lib/cn';
import {
  DEFAULT_COUNTRY,
  INVALID_PHONE_MESSAGE,
  OTHER_COUNTRY,
  PHONE_COUNTRIES,
  composePhone,
  countryForDigits,
  isValidPhone,
  splitPhone,
  type PhoneCountryChoice,
} from '../../lib/phone';
import { STAFF_PHONE_COPY, type PhoneCopy } from '../../features/patients/patientFieldsCopy';

export interface PhoneInputProps {
  /** Stored value: E.164 once valid (for example +919876543210), or what has been typed so far. */
  value: string | null | undefined;
  onChange: (value: string) => void;
  onBlur?: () => void;
  id?: string;
  disabled?: boolean;
  /** Message from the form (for example a save that was refused). Shown under the field. */
  errorMessage?: string | null;
  autoFocus?: boolean;
  className?: string;
  /** Words in another language; the CRM's English is the default. */
  copy?: PhoneCopy;
}

/**
 * The one phone field of the CRM: country code select (+91 first), a number box
 * that checks while typing, and a check mark once the number is valid.
 * Pasting "+91 98765 43210", "098765 43210" or "9876543210" all work.
 */
export function PhoneInput({ value, onChange, onBlur, id, disabled, errorMessage, autoFocus, className, copy = STAFF_PHONE_COPY }: PhoneInputProps) {
  const [country, setCountry] = React.useState<PhoneCountryChoice>(() => splitPhone(value).country);
  const [text, setText] = React.useState(() => splitPhone(value).national);
  const [touched, setTouched] = React.useState(false);
  const [seenValue, setSeenValue] = React.useState(value);
  const errorId = `${id ?? 'phone'}-error`;

  // A value set from outside (a form reset, an edit form that loaded late) replaces what is shown.
  // What this field itself produced is left alone, so typing is never rewritten under the cursor.
  // The previous value is kept in state and compared while rendering, so no effect is needed.
  if (value !== seenValue) {
    setSeenValue(value);
    if ((value ?? '') !== composePhone(country, text)) {
      const next = splitPhone(value);
      setCountry(next.country);
      setText(next.national);
    }
  }

  const composed = composePhone(country, text);
  const valid = composed !== '' && isValidPhone(composed);
  const showInvalid = touched && text.trim() !== '' && !valid;
  const given = errorMessage === INVALID_PHONE_MESSAGE ? copy.invalid : errorMessage;
  const message = showInvalid ? copy.invalid : given || null;

  const update = (nextCountry: PhoneCountryChoice, nextText: string) => {
    setCountry(nextCountry);
    setText(nextText);
    onChange(composePhone(nextCountry, nextText));
  };

  const handleText = (raw: string) => {
    const trimmed = raw.trim();
    if (trimmed.startsWith('+') || trimmed.startsWith('00')) {
      // Typed or pasted with a country code: pick the matching country.
      const digits = trimmed.replace(/\D/g, '').replace(/^00/, '');
      const hit = countryForDigits(trimmed.startsWith('00') ? trimmed.slice(2).replace(/\D/g, '') : digits);
      if (hit && hit.rest) {
        update(hit.country.code, hit.rest);
        return;
      }
      update(OTHER_COUNTRY, raw);
      return;
    }
    update(country, raw);
  };

  return (
    <div className={className}>
      <div
        className={cn(
          'flex h-10 w-full items-stretch overflow-hidden rounded-[10px] border bg-card transition-colors max-md:h-[42px] dark:bg-slate-900',
          'focus-within:border-grove focus-within:ring-2 focus-within:ring-grove/15',
          message ? 'border-danger' : valid ? 'border-grove' : 'border-line dark:border-slate-700',
          disabled && 'cursor-not-allowed opacity-60',
        )}
      >
        <select
          aria-label={copy.countryCode}
          value={country}
          disabled={disabled}
          onChange={(e) => update(e.target.value as PhoneCountryChoice, country === OTHER_COUNTRY ? '' : text)}
          className="h-full shrink-0 cursor-pointer border-0 border-r border-line bg-transparent pl-2 pr-1 text-sm text-ink outline-none dark:text-white"
        >
          {PHONE_COUNTRIES.map((c) => (
            <option key={c.code} value={c.code}>
              {c.code} +{c.dial}
            </option>
          ))}
          <option value={OTHER_COUNTRY}>{copy.otherCountry}</option>
        </select>
        <input
          id={id}
          type="tel"
          inputMode="tel"
          autoComplete="tel-national"
          autoFocus={autoFocus}
          disabled={disabled}
          value={text}
          onChange={(e) => handleText(e.target.value)}
          onBlur={() => {
            setTouched(true);
            onBlur?.();
          }}
          placeholder={country === OTHER_COUNTRY ? '+33 6 12 34 56 78' : country === DEFAULT_COUNTRY ? '98765 43210' : copy.number}
          aria-invalid={message ? true : undefined}
          aria-describedby={message ? errorId : undefined}
          className="h-full min-w-0 flex-1 border-0 bg-transparent px-3 text-sm text-ink outline-none placeholder:text-slate-400 dark:text-white"
        />
        {valid && (
          <span className="flex items-center pr-3 text-grove" role="img" aria-label={copy.valid} data-testid="phone-valid">
            <Check className="h-4 w-4" aria-hidden="true" />
          </span>
        )}
      </div>
      {message && (
        <p id={errorId} role="alert" className="mt-1.5 text-xs font-medium text-danger">
          {message}
        </p>
      )}
    </div>
  );
}
