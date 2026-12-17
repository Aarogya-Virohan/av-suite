'use client';

import React, { useEffect, useState } from 'react';
import { useParams } from 'next/navigation';
import { CheckCircle2, Info, Loader2, Stethoscope } from 'lucide-react';
import { apiClient } from '../../../../lib/api-client';
import { Button } from '../../../../components/ui/brand';
import { useBookingLanguage, useDictionary } from '../../../../lib/i18n';
import { LanguageMenu } from '../../../../lib/i18n/LanguageMenu';
import { PublicPatientForm } from '../../../../features/booking/PublicPatientForm';

interface ClinicBranding {
  clinic_id: string;
  name: string;
  logo_url: string | null;
  brand_color: string | null;
  documents_enabled?: boolean;
}

export default function PublicBookingPage() {
  const params = useParams();
  const clinicSlug = (params?.clinicSlug as string) || '';

  // The clinic is verified with the server before the form is shown, and its
  // real name comes from the server.
  const [clinic, setClinic] = useState<ClinicBranding | null>(null);
  const [state, setState] = useState<'loading' | 'ready' | 'unavailable' | 'error'>('loading');
  const [attempt, setAttempt] = useState(0);
  const { lang: language, choose, ready } = useBookingLanguage();
  const [sent, setSent] = useState<{ withDate: boolean } | null>(null);
  const t = useDictionary(language);

  useEffect(() => {
    document.title = clinic ? `${t.title} · ${clinic.name}` : t.title;
  }, [t, clinic]);

  useEffect(() => {
    if (!clinicSlug) {
      setState('unavailable');
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const res = await apiClient.get(`/booking/branding/${encodeURIComponent(clinicSlug)}`);
        const data = (res.data?.data ?? res.data) as ClinicBranding | undefined;
        if (cancelled) return;
        if (data?.clinic_id) {
          setClinic(data);
          setState('ready');
        } else {
          setState('unavailable');
        }
      } catch (err: any) {
        if (!cancelled) setState(err?.response?.status === 404 ? 'unavailable' : 'error');
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [clinicSlug, attempt]);

  const toggle = (
    <div className="flex justify-end">
      <LanguageMenu lang={t.code} onChange={choose} label={t.languageLabel} />
    </div>
  );

  const shell = (children: React.ReactNode) => (
    <main className="min-h-screen bg-canvas px-3 py-4 md:p-8">
      <div className="mx-auto w-full max-w-xl space-y-3">
        {toggle}
        <div className="overflow-hidden rounded-2xl border border-line bg-card shadow-hero">{children}</div>
      </div>
    </main>
  );

  if (state === 'loading' || !ready) {
    return shell(
      <div className="flex items-center justify-center gap-2 p-12 text-sm text-muted">
        <Loader2 className="h-5 w-5 animate-spin text-grove" /> {t.loading}
      </div>,
    );
  }

  if (state !== 'ready' || !clinic) {
    return shell(
      <div className="space-y-4 p-8 text-center">
        <div className="mx-auto grid h-14 w-14 place-items-center rounded-full bg-grove-wash text-grove">
          <Info className="h-7 w-7" />
        </div>
        <h1 className="font-display text-lg font-bold text-ink">{state === 'unavailable' ? t.unavailable : t.loadFailed}</h1>
        {state === 'error' && (
          <Button
            variant="secondary"
            onClick={() => {
              setState('loading');
              setAttempt((n) => n + 1);
            }}
          >
            {t.tryAgain}
          </Button>
        )}
      </div>,
    );
  }

  return shell(
    <>
      <div className="flex items-center gap-3 px-5 py-5 text-white md:px-8" style={{ background: clinic.brand_color || '#0b1238' }}>
        <span className="grid h-11 w-11 shrink-0 place-items-center overflow-hidden rounded-xl bg-white p-1">
          {clinic.logo_url ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={clinic.logo_url} alt="" className="h-full w-full object-contain" />
          ) : (
            <Stethoscope className="h-5 w-5 text-grove" />
          )}
        </span>
        <div className="min-w-0">
          <h1 className="font-display text-lg font-bold">{t.title}</h1>
          <p className="break-words text-sm text-white/80">{clinic.name}</p>
        </div>
      </div>

      {sent ? (
        <div className="space-y-4 p-8 text-center" role="status">
          <div className="mx-auto grid h-16 w-16 place-items-center rounded-full bg-ok-wash text-ok">
            <CheckCircle2 className="h-9 w-9" />
          </div>
          <h2 className="font-display text-2xl font-bold text-ink">{t.thankYou}</h2>
          <p className="text-sm leading-relaxed text-muted">{sent.withDate ? t.successWithDate : t.successNoDate}</p>
          <Button variant="secondary" onClick={() => setSent(null)}>
            {t.sendAnother}
          </Button>
        </div>
      ) : (
        <div className="p-5 md:p-8">
          <PublicPatientForm
            t={t}
            clinicId={clinic.clinic_id}
            documentsEnabled={clinic.documents_enabled !== false}
            onSent={(withDate) => {
              setSent({ withDate });
              window.scrollTo({ top: 0 });
            }}
          />
        </div>
      )}
    </>,
  );
}
