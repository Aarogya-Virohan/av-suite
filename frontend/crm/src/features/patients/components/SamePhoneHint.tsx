'use client';

import React from 'react';
import Link from 'next/link';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../../../lib/api-client';
import { hasCapability } from '../../../config/permissions';
import { useAuthStore } from '../../../store';
import { normalizePhone } from '../../../lib/phone';
import type { Patient } from '../../../types/api';
import { PATIENTS_QUERY_KEY, usePatientCaseId } from '../api';

/** Longest wait for the answer when someone presses Save before it is there. */
const MAX_WAIT_MS = 4000;
const SHOWN = 5;
/** A hint that came up this recently was not read yet when Save was pressed. */
const TIME_TO_SEE_MS = 700;

const lookup = (number: string | null) => ({
  queryKey: [...PATIENTS_QUERY_KEY, 'same-phone', number],
  queryFn: async (): Promise<Patient[]> => {
    const res = await apiClient.get('/patients', { params: { search: number, page: 1, page_size: 50, sort: 'created', order: 'asc' } });
    const rows: Patient[] = res.data?.data ?? [];
    return rows.filter((p) => normalizePhone(p.phone) === number);
  },
  staleTime: 15_000,
  retry: false,
});

/**
 * Other patients with the phone number typed in a form. Only a hint: families
 * share a phone, and when the lookup fails or takes long the form just saves.
 * People who may not see patients get no hint and no request is made.
 */
export function useSamePhone(phone: string | null | undefined, { enabled, skipId }: { enabled: boolean; skipId?: string }) {
  const queryClient = useQueryClient();
  // Subscribed, so the hint follows the permissions when they arrive or change.
  useAuthStore((s) => s.capabilities);
  const number = normalizePhone(phone);
  const active = enabled && !!number && hasCapability('patients.view');
  const { data } = useQuery({ ...lookup(number), enabled: active });
  const others = (rows: Patient[] | undefined) => (active && rows ? rows.filter((p) => p.id !== skipId) : []);
  const found = others(data);
  const hinted = found.length > 0 ? number : null;
  const shownAt = React.useRef(0);
  React.useEffect(() => {
    if (hinted) shownAt.current = Date.now();
  }, [hinted]);

  /** True when the hint appears only now, so the person has not seen it before pressing Save. Press again to save. */
  const isNews = async (): Promise<boolean> => {
    if (!active) return false;
    if (found.length > 0) return Date.now() - shownAt.current < TIME_TO_SEE_MS;
    let timer: ReturnType<typeof setTimeout> | undefined;
    try {
      const rows = await Promise.race([
        queryClient.fetchQuery(lookup(number)),
        new Promise<Patient[]>((done) => {
          timer = setTimeout(() => done([]), MAX_WAIT_MS);
        }),
      ]);
      return others(rows).length > 0;
    } catch {
      return false;
    } finally {
      clearTimeout(timer);
    }
  };

  return { found, isNews };
}

export function SamePhoneHint({ found }: { found: Patient[] }) {
  const caseId = usePatientCaseId();
  if (found.length === 0) return null;
  return (
    <div role="status" className="space-y-1.5 rounded-xl border border-line bg-canvas p-3 text-sm text-ink">
      <p className="font-semibold">This phone number is already saved for:</p>
      <ul className="space-y-1">
        {found.slice(0, SHOWN).map((p) => (
          <li key={p.id}>
            <Link
              href={`/patients/${p.id}`}
              target="_blank"
              className="inline-flex flex-wrap items-center gap-x-2 break-words font-semibold text-grove hover:text-grove-hover max-md:min-h-10"
            >
              <span className="min-w-0 break-words">{[p.first_name, p.last_name].filter(Boolean).join(' ') || 'Patient without a name'}</span>
              <span className="text-xs font-normal text-muted">{caseId(p.display_number)}</span>
            </Link>
          </li>
        ))}
      </ul>
      {found.length > SHOWN && <p className="text-xs text-muted">and {found.length - SHOWN} more</p>}
      <p className="text-xs text-muted">Families often share a phone. If this is somebody else, save anyway.</p>
    </div>
  );
}
