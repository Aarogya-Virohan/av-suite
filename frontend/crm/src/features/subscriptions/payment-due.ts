import { useQuery } from '@tanstack/react-query';
import { apiClient, apiErrorCode } from '../../lib/api-client';

/** A row of GET /subscriptions/mine, only the fields used here. */
export interface SubscriptionRow {
  id: string;
  plan_name: string;
  tools?: { id: string; name: string }[] | null;
  paid_until: string | null;
  payment_action: string | null;
}

/** The clinic's subscriptions. Clinic admin only; the caller checks the role. */
export function useMySubscriptions(clinicId: string | null) {
  return useQuery({
    queryKey: ['subscriptions', 'mine', clinicId],
    staleTime: 5 * 60 * 1000,
    retry: false,
    // AppShell mounts again on every page: a failed first request is not repeated there.
    retryOnMount: false,
    // While a payment is due, the person may come back from paying in another tab
    // before the 5 minutes are over, so ask on every return.
    refetchOnWindowFocus: (query) => (paymentsDue(query.state.data as SubscriptionRow[] | undefined).length ? 'always' : true),
    queryFn: async (): Promise<SubscriptionRow[]> => {
      try {
        const res = await apiClient.get('/subscriptions/mine');
        return (res.data?.data?.subscriptions ?? []) as SubscriptionRow[];
      } catch (error) {
        // Payments are off: the same as no subscription.
        if (apiErrorCode(error) === 'PAYMENTS_NOT_AVAILABLE') return [];
        throw error;
      }
    },
  });
}

/** The rows the clinic admin can act on. Unknown actions are left out. */
export function paymentsDue(rows: SubscriptionRow[] | undefined): SubscriptionRow[] {
  return (rows ?? []).filter((r) => r.payment_action === 'update_payment' || r.payment_action === 'buy_again');
}

/** "A", "A and B", "A, B and C"; the plan name when the row has no tools. */
export function toolNames(row: SubscriptionRow): string {
  const names = (row.tools ?? []).map((t) => t.name).filter(Boolean);
  if (names.length === 0) return row.plan_name;
  if (names.length === 1) return names[0];
  return `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`;
}

/** The end of the paid period as a date in India, or null when it is over or not known. */
export function openUntil(paidUntil: string | null, now: Date = new Date()): string | null {
  const end = new Date(paidUntil ?? '');
  if (!(end.getTime() > now.getTime())) return null;
  return new Intl.DateTimeFormat('en-IN', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone: 'Asia/Kolkata',
  }).format(end);
}

/**
 * Asks for the payment link. Called at the click only; the link is returned to
 * the caller and kept nowhere (no query or mutation cache).
 */
export async function fetchPaymentLink(subscriptionId: string): Promise<string> {
  const res = await apiClient.get(`/subscriptions/${encodeURIComponent(subscriptionId)}/payment-link`);
  // new URL() throws on anything that is not a full address.
  const link = new URL(String(res.data?.data?.url));
  if (link.protocol !== 'https:') throw new Error('No usable payment link');
  return link.href;
}
