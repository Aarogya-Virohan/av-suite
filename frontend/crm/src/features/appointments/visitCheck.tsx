'use client';

import React from 'react';
import { AlertTriangle, Loader2 } from 'lucide-react';
import { apiClient } from '../../lib/api-client';
import { Button } from '../../components/ui/brand';
import { hasCapability } from '../../config/permissions';
import { clinicTime, clinicToday } from '../../lib/datetime';
import type { Appointment } from '../../types/api';
import { addDays, APPOINTMENTS_DAY_LIMIT, appointmentDayLabel, overlapping } from './listing';

/*
 * What to ask before a visit is saved (Book Visit, Reschedule, booking
 * request). Always a question, never a block: some clinics treat two patients
 * together, and some enter visits later.
 */

export interface VisitPlan {
  therapistId: string;
  /** Start as an ISO moment. */
  startISO: string;
  minutes: number;
  /** The visit that is being moved; it cannot clash with itself. */
  exceptId?: string;
}

const MAX_LINES = 3;
/** A slow answer must not hold up the booking: after this the person is asked instead. */
const CHECK_TIMEOUT_MS = 8_000;

export function clashLine(apt: Appointment): string {
  const end = new Date(new Date(apt.scheduled_at).getTime() + apt.duration_minutes * 60_000).toISOString();
  return `${apt.therapist_name || 'This therapist'} already has a visit with ${apt.patient_name || 'another patient'} on ${appointmentDayLabel(apt.scheduled_at)}, ${clinicTime(apt.scheduled_at)} to ${clinicTime(end)}.`;
}

export function clashLines(clashes: Appointment[]): string[] {
  const lines = clashes.slice(0, MAX_LINES).map(clashLine);
  const more = clashes.length - lines.length;
  return more > 0 ? [...lines, `And ${more} more ${more === 1 ? 'visit' : 'visits'} at this time.`] : lines;
}

/**
 * The therapist's other visits at this time, read fresh from the server at the
 * moment of saving: a list loaded earlier misses what a colleague just booked.
 */
export async function clashQuestions(plan: VisitPlan): Promise<string[]> {
  if (!hasCapability('appointments.view')) return [];
  const start = new Date(plan.startISO);
  if (!plan.therapistId || Number.isNaN(start.getTime())) return [];
  const day = clinicToday(start);
  try {
    const res = await apiClient.get('/appointments', {
      timeout: CHECK_TIMEOUT_MS,
      params: {
        start_date: addDays(day, -1),
        end_date: addDays(day, 1),
        therapist: plan.therapistId,
        order: 'asc',
        offset: 0,
        limit: APPOINTMENTS_DAY_LIMIT,
      },
    });
    const items: Appointment[] = Array.isArray(res.data?.items) ? res.data.items : [];
    return clashLines(overlapping(items, plan.therapistId, plan.startISO, plan.minutes, plan.exceptId));
  } catch {
    return ["Could not check this therapist's other visits at this time."];
  }
}

/** A visit on an earlier day than today in India. Earlier today is normal: the patient has just been here. */
export function pastLines(startISO: string): string[] {
  const start = new Date(startISO);
  if (Number.isNaN(start.getTime()) || clinicToday(start) >= clinicToday()) return [];
  return [`This is in the past: ${appointmentDayLabel(startISO)}, ${clinicTime(startISO)}.`];
}

export interface VisitQuestion {
  lines: string[];
  confirmLabel: string;
}

/** Everything to ask about a visit, or null when there is nothing to ask. */
export async function visitQuestion(plan: VisitPlan & { timeChanged?: boolean }): Promise<VisitQuestion | null> {
  const past = plan.timeChanged === false ? [] : pastLines(plan.startISO);
  const clashes = await clashQuestions(plan);
  if (past.length + clashes.length === 0) return null;
  return { lines: [...past, ...clashes], confirmLabel: clashes.length > 0 ? 'Book anyway' : 'Save anyway' };
}

/** The question itself. The safe button has the focus. */
export function AskBeforeSaving({
  lines,
  confirmLabel,
  busy,
  onConfirm,
  onBack,
}: {
  lines: string[];
  confirmLabel: string;
  busy: boolean;
  onConfirm: () => void;
  onBack: () => void;
}) {
  return (
    <div role="alertdialog" aria-label="Please check this visit" className="space-y-3 rounded-xl border border-warn/30 bg-warn-wash p-3">
      <div className="flex items-start gap-2 text-sm font-medium text-warn">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
        <div className="min-w-0 space-y-1">
          {lines.map((line, i) => (
            <p key={i} className="[overflow-wrap:anywhere]">
              {line}
            </p>
          ))}
        </div>
      </div>
      <div className="flex flex-wrap justify-end gap-2">
        <Button type="button" variant="secondary" autoFocus disabled={busy} onClick={onBack}>
          Go back
        </Button>
        <Button type="button" disabled={busy} onClick={onConfirm}>
          {busy && <Loader2 className="h-4 w-4 animate-spin" />}
          <span>{confirmLabel}</span>
        </Button>
      </div>
    </div>
  );
}
