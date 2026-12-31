'use client';

import React from 'react';
import { PhoneCall } from 'lucide-react';
import { Card, CardHeader } from '../../components/ui/brand';
import { useAuthStore } from '../../store';
import { useEnabledProducts, toolLink } from '../hub/tools';
import { toolUrl } from '../../lib/hub';
import {
  PRIORITY_TEXT,
  type PriorityItem,
  canSeePriority,
  formatPriorityTime,
  usePriorityContacts,
} from './priority';

const LINK_CLASS =
  'inline-flex h-10 shrink-0 items-center rounded-lg border border-grove-hover bg-grove px-3.5 text-xs font-semibold text-white transition-colors hover:bg-grove-hover';

function usePriority() {
  const role = useAuthStore((s) => s.role);
  const capabilities = useAuthStore((s) => s.capabilities);
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const { data: enabledProducts } = useEnabledProducts(isAuthenticated);
  const allowed = canSeePriority(role, capabilities, enabledProducts);
  const query = usePriorityContacts(allowed);
  // Empty or failed: show nothing.
  return allowed && !query.isError ? query.data ?? [] : [];
}

function OpenLink({ patientId }: { patientId: string }) {
  if (!toolUrl('screening')) return null;
  return (
    <a href={toolLink('screening', patientId)} className={LINK_CLASS}>
      {PRIORITY_TEXT.open}
    </a>
  );
}

/** Dashboard: everyone the clinic should call today. */
export function PriorityContactsCard() {
  const items = usePriority();
  if (!items.length) return null;
  return (
    <Card data-testid="priority-contacts" className="border-l-4 border-l-grove p-5">
      <CardHeader title={PRIORITY_TEXT.title} className="mb-1" />
      <p className="mb-3 text-sm text-muted">{PRIORITY_TEXT.dashboard}</p>
      <ul className="divide-y divide-line">
        {items.map((item: PriorityItem) => (
          <li key={item.session_id} className="flex flex-wrap items-center gap-3 py-2.5">
            {/* The whole name, on as many lines as it needs. The button goes below when there is no room next to 12 rem of name. */}
            <div className="flex min-w-0 flex-[1_1_12rem] items-center gap-2.5">
              <PhoneCall className="h-4 w-4 shrink-0 text-grove" aria-hidden="true" />
              <div className="min-w-0">
                <p className="text-sm font-semibold text-ink [overflow-wrap:anywhere]">{item.patient_name}</p>
                <p className="text-xs text-muted">{formatPriorityTime(item.activity_at)}</p>
              </div>
            </div>
            <OpenLink patientId={item.patient_id} />
          </li>
        ))}
      </ul>
    </Card>
  );
}

/** Patient page: a strip when this patient is on the list. */
export function PriorityContactStrip({ patientId }: { patientId: string }) {
  const mine = usePriority().filter((i) => i.patient_id === patientId);
  if (!mine.length) return null;
  const latest = mine.reduce((a, b) => (a.activity_at > b.activity_at ? a : b));
  return (
    <Card
      data-testid="priority-strip"
      className="flex flex-col gap-3 border-l-4 border-l-grove p-4 sm:flex-row sm:items-center sm:justify-between"
    >
      <div className="flex min-w-0 items-start gap-2.5">
        <PhoneCall className="mt-0.5 h-4 w-4 shrink-0 text-grove" aria-hidden="true" />
        <div className="min-w-0">
          <p className="text-sm font-semibold text-ink">{PRIORITY_TEXT.title}</p>
          <p className="text-sm text-muted">{PRIORITY_TEXT.patient}</p>
          <p className="text-xs text-muted">{formatPriorityTime(latest.activity_at)}</p>
        </div>
      </div>
      <OpenLink patientId={patientId} />
    </Card>
  );
}
