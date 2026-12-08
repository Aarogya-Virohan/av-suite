'use client';

import React, { useEffect, useRef, useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { Loader2 } from 'lucide-react';
import { apiClient } from '../../lib/api-client';
import { Button, FieldLabel, inputClass } from '../../components/ui/brand';
import { patientFormSchema, type PatientFormValues } from '../../lib/schemas';
import type { Dictionary, PatientDocumentCategory } from '../../lib/i18n';
import { clinicToday } from '../../lib/datetime';
import { PatientFormFields } from '../patients/components/PatientFormFields';
import { DocumentPicker, type PendingDocument } from '../patients/components/NewPatientDocuments';
import { EMPTY_PATIENT, MAX_FORM_FILES, SLOTS, submissionBody, submissionData, submissionError } from './publicForm';

const sectionTitle = 'border-b border-line pb-1.5 text-xs font-bold uppercase tracking-wider text-grove';

export interface PublicPatientFormProps {
  t: Dictionary;
  clinicId: string;
  documentsEnabled: boolean;
  onSent: (withDate: boolean) => void;
}

/**
 * The clinic's one patient form. The patient fields are the CRM's own
 * (PatientFormFields + patientFormSchema); only the words differ.
 */
export function PublicPatientForm({ t, clinicId, documentsEnabled, onSent }: PublicPatientFormProps) {
  const {
    register,
    handleSubmit,
    control,
    trigger,
    formState: { errors, isSubmitting, isSubmitted },
  } = useForm<PatientFormValues>({ resolver: zodResolver(patientFormSchema), defaultValues: EMPTY_PATIENT });

  const [documents, setDocuments] = useState<PendingDocument[]>([]);
  const [preferredDate, setPreferredDate] = useState('');
  const [preferredSlot, setPreferredSlot] = useState('');
  const [consent, setConsent] = useState(false);
  const [consentError, setConsentError] = useState(false);
  const [problem, setProblem] = useState<number | 'fields' | 'security' | 'generic' | null>(null);
  const [minDate, setMinDate] = useState('');
  const website = useRef<HTMLInputElement>(null);
  const sending = useRef(false);
  const [turnstileToken, setTurnstileToken] = useState<string | null>(null);
  const turnstileSiteKey = process.env.NEXT_PUBLIC_TURNSTILE_SITE_KEY;

  // Set after mount so server and client markup match. The clinic's day (IST),
  // which is what the server checks against.
  useEffect(() => setMinDate(clinicToday()), []);

  useEffect(() => {
    if (!turnstileSiteKey) return;
    if (!document.getElementById('cf-turnstile-script')) {
      const script = document.createElement('script');
      script.id = 'cf-turnstile-script';
      script.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js';
      script.async = true;
      script.defer = true;
      document.head.appendChild(script);
    }
    const interval = setInterval(() => {
      const turnstile = (window as any).turnstile;
      if (!turnstile) return;
      clearInterval(interval);
      const container = document.getElementById('turnstile-container');
      if (container && !container.hasChildNodes()) {
        turnstile.render('#turnstile-container', { sitekey: turnstileSiteKey, callback: setTurnstileToken });
      }
    }, 100);
    return () => clearInterval(interval);
  }, [turnstileSiteKey]);

  const categories = (Object.keys(t.categories) as PatientDocumentCategory[]).map((value) => ({
    value,
    label: t.categories[value],
  }));

  const send = async (values: PatientFormValues) => {
    if (sending.current) return;
    if (!consent) {
      setConsentError(true);
      return;
    }
    if (turnstileSiteKey && !turnstileToken) {
      setProblem('security');
      return;
    }
    sending.current = true;
    setProblem(null);
    const data = submissionData(values, {
      preferredDate,
      preferredSlot,
      language: t.code,
      website: website.current?.value ?? '',
      turnstileToken,
    });
    const url = `/booking/request?clinic_id=${clinicId}`;
    try {
      if (documents.length) {
        await apiClient.post(url, submissionBody(data, documents), {
          headers: { 'Content-Type': 'multipart/form-data' },
        });
      } else {
        await apiClient.post(url, data);
      }
      onSent(!!preferredDate);
    } catch (err: any) {
      setProblem(err?.response?.status ?? 'generic');
      // A used security token cannot be sent again.
      (window as any).turnstile?.reset?.();
      setTurnstileToken(null);
    } finally {
      sending.current = false;
    }
  };

  // "Check the highlighted fields" goes away once nothing is highlighted.
  const highlighted = Object.keys(errors).length > 0 || consentError;
  const message =
    problem === null || (problem === 'fields' && !highlighted)
      ? null
      : problem === 'fields'
        ? t.checkFields
        : problem === 'security'
          ? t.securityCheck
          : submissionError(typeof problem === 'number' ? problem : undefined, t);

  // Messages shown before a language change stay in step with the new language.
  useEffect(() => {
    if (isSubmitted) void trigger();
  }, [t.code]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <form
      noValidate
      onSubmit={(e) =>
        handleSubmit(send, () => {
          setConsentError(!consent);
          setProblem('fields');
        })(e)
      }
      className="space-y-6"
    >
      <p className="text-xs text-muted">{t.intro}</p>

      <PatientFormFields register={register} control={control} errors={errors} idPrefix="public-patient" copy={t.fields} />

      {documentsEnabled && (
        <DocumentPicker
          value={documents}
          onChange={setDocuments}
          categories={categories}
          maxFiles={MAX_FORM_FILES}
          copy={t.documents}
          forPatient
        />
      )}

      <section className="space-y-3" aria-labelledby="visit-section">
        <h3 id="visit-section" className={sectionTitle}>
          {t.visitSection}
        </h3>
        <p className="text-xs text-muted">{t.visitHelp}</p>
        <div className="grid grid-cols-1 gap-4 min-[400px]:grid-cols-2">
          <div>
            <FieldLabel htmlFor="visit-date">{t.preferredDate}</FieldLabel>
            <input
              id="visit-date"
              type="date"
              value={preferredDate}
              min={minDate || undefined}
              onChange={(e) => setPreferredDate(e.target.value)}
              className={inputClass}
            />
          </div>
          <div>
            <FieldLabel htmlFor="visit-slot">{t.preferredSlot}</FieldLabel>
            <select
              id="visit-slot"
              value={preferredSlot}
              disabled={!preferredDate}
              onChange={(e) => setPreferredSlot(e.target.value)}
              className={inputClass}
            >
              <option value="">{t.anyTime}</option>
              {SLOTS.map((slot) => (
                <option key={slot} value={slot}>
                  {slot}
                </option>
              ))}
            </select>
          </div>
        </div>
      </section>

      {/* Hidden from people and screen readers; only a script fills it. */}
      <div aria-hidden="true" className="absolute -left-[9999px] h-px w-px overflow-hidden">
        <label>
          Website
          <input ref={website} type="text" name="website" tabIndex={-1} autoComplete="off" />
        </label>
      </div>

      <div>
        <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-line bg-canvas p-3 text-sm text-ink">
          <input
            type="checkbox"
            checked={consent}
            onChange={(e) => {
              setConsent(e.target.checked);
              setConsentError(false);
            }}
            aria-invalid={consentError || undefined}
            className="mt-0.5 h-4 w-4 shrink-0 accent-[#1c7a54]"
          />
          <span>{t.consent} *</span>
        </label>
        {consentError && (
          <p role="alert" className="mt-1.5 text-xs font-medium text-danger">
            {t.consentMissing}
          </p>
        )}
      </div>

      {turnstileSiteKey && <div id="turnstile-container" className="flex min-h-[65px] justify-center" />}

      {message && (
        <p role="alert" className="rounded-xl border border-line bg-canvas px-3 py-2 text-sm font-medium text-ink">
          {message}
        </p>
      )}

      <Button type="submit" disabled={isSubmitting} className="w-full">
        {isSubmitting && <Loader2 className="h-4 w-4 animate-spin" />}
        <span>{isSubmitting ? t.sending : t.submit}</span>
      </Button>
    </form>
  );
}
