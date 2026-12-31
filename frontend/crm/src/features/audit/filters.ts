/**
 * The four filters of the Audit Log (D-051): who, when, what and which patient.
 * The address keeps the choice itself ("today"), never the dates worked out from
 * it, so the same link is right tomorrow.
 */
import { clinicDayRange, clinicToday, shiftDay } from '../../lib/datetime';
import type { ListStateConfig } from '../../lib/list-state';

export const WHEN_OPTIONS = [
  { value: 'today', label: 'Today' },
  { value: '7d', label: 'Last 7 days' },
  { value: '30d', label: 'Last 30 days' },
  { value: 'dates', label: 'Choose dates' },
] as const;

export const WHAT_OPTIONS = [
  { value: 'patients', label: 'Patients' },
  { value: 'visits', label: 'Visits' },
  { value: 'leads', label: 'Leads' },
  { value: 'billing', label: 'Billing' },
  { value: 'clinical', label: 'Clinical notes and prescriptions' },
  { value: 'screening', label: 'Screening' },
  { value: 'staff', label: 'Staff and access' },
  { value: 'settings', label: 'Clinic settings' },
  { value: 'downloads', label: 'Downloads' },
  { value: 'opened', label: 'Opened records' },
] as const;

export const AUDIT_PREFIX = 'audit';

export function whatOptions(canSeeScreening: boolean) {
  return WHAT_OPTIONS.filter((o) => canSeeScreening || o.value !== 'screening');
}

/** A filter this person does not have is not read from the address either. */
export function auditListConfig(canSeeScreening: boolean, canSeePatients: boolean): ListStateConfig {
  return {
    prefix: AUDIT_PREFIX,
    // Always newest first; an old address with another order is ignored.
    sorts: ['created'],
    defaultSort: 'created',
    defaultOrder: 'desc',
    filters: {
      who: null,
      when: WHEN_OPTIONS.map((o) => o.value),
      from: null,
      to: null,
      what: whatOptions(canSeeScreening).map((o) => o.value),
      ...(canSeePatients ? { patient: null } : {}),
    },
    pageSizes: [50],
    defaultSize: 50,
  };
}

export interface AuditQuery {
  user_id?: string;
  start_date?: string;
  end_date?: string;
  area?: string;
  patient_id?: string;
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const id = (value: string | undefined) => (value && UUID.test(value) ? value : undefined);

/** First and last India day of a choice; an empty side is open. */
function days(filters: Record<string, string>, today: string): { from?: string; to?: string } {
  switch (filters.when) {
    case 'today':
      return { from: today, to: today };
    case '7d':
      return { from: shiftDay(today, -6), to: today };
    case '30d':
      return { from: shiftDay(today, -29), to: today };
    case 'dates':
      return { from: filters.from, to: filters.to };
    default:
      return {};
  }
}

/** What the server is asked for. */
export function auditQuery(filters: Record<string, string>, today: string = clinicToday()): AuditQuery {
  const { from, to } = days(filters, today);
  const query: AuditQuery = {
    user_id: id(filters.who),
    start_date: from ? clinicDayRange(from)?.start : undefined,
    end_date: to ? clinicDayRange(to)?.end : undefined,
    area: filters.what || undefined,
    patient_id: id(filters.patient),
  };
  return Object.fromEntries(Object.entries(query).filter(([, value]) => value !== undefined));
}
