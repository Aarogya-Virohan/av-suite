'use client';

import React from 'react';
import { CreditCard, Loader2 } from 'lucide-react';
import { useAuthStore } from '../../store';
import { marketplaceUrl } from '../../lib/marketplace';
import { apiErrorCode } from '../../lib/api-client';
import { fetchPaymentLink, openUntil, paymentsDue, toolNames, useMySubscriptions } from '../../features/subscriptions/payment-due';
import { Button, Card, IconChip, buttonVariants } from '../ui/brand';
import { cn } from '../../lib/cn';

const LINK_FAILED = 'We could not open the payment page just now. Please try again in a moment.';

/** Tells the clinic admin that an automatic payment did not go through, and how to fix it. */
export function PaymentBanner() {
  const role = useAuthStore((s) => s.role);
  const clinicId = useAuthStore((s) => s.clinicId);
  const marketplace = marketplaceUrl();
  if (!marketplace || role !== 'admin') return null;
  return <PaymentRows key={clinicId} marketplace={marketplace} clinicId={clinicId} />;
}

interface Notice {
  id: string;
  text: string;
  /** Stays on screen when its row is gone after loading the list again. */
  outlivesRow: boolean;
}

function PaymentRows({ marketplace, clinicId }: { marketplace: string; clinicId: string | null }) {
  const { data, refetch } = useMySubscriptions(clinicId);
  const [opening, setOpening] = React.useState<string | null>(null);
  const [notice, setNotice] = React.useState<Notice | null>(null);
  const busy = React.useRef(false);
  const mounted = React.useRef(false);
  const textId = React.useId();

  React.useEffect(() => {
    mounted.current = true;
    // The browser's back button can bring this page back exactly as it was left.
    const onPageShow = (event: PageTransitionEvent) => {
      if (!event.persisted) return;
      busy.current = false;
      setOpening(null);
      setNotice(null);
      void refetch();
    };
    window.addEventListener('pageshow', onPageShow);
    return () => {
      mounted.current = false;
      window.removeEventListener('pageshow', onPageShow);
    };
  }, [refetch]);

  const openPaymentPage = async (id: string) => {
    if (busy.current) return;
    busy.current = true;
    setOpening(id);
    setNotice(null);
    try {
      const link = await fetchPaymentLink(id);
      // The person went to another page meanwhile: do not take them away from it.
      // Otherwise the button stays off until the payment page replaces this one.
      if (mounted.current) window.location.assign(link);
    } catch (error) {
      if (!mounted.current) return;
      const notNeeded = apiErrorCode(error) === 'PAYMENT_UPDATE_NOT_NEEDED';
      setNotice({ id, text: notNeeded ? (error as Error).message : LINK_FAILED, outlivesRow: notNeeded });
      busy.current = false;
      setOpening(null);
      if (notNeeded) void refetch();
    }
  };

  const rows = paymentsDue(data);
  const lone = notice?.outlivesRow && !rows.some((r) => r.id === notice.id) ? notice.text : null;
  if (rows.length === 0 && !lone) return null;

  return (
    <Card
      role="status"
      aria-atomic="false"
      data-testid="payment-banner"
      className="no-print mb-5 divide-y divide-line px-4 md:px-5"
    >
      {lone && <p className="py-4 text-sm text-ink-2">{lone}</p>}
      {rows.map((row) => {
        const until = row.payment_action === 'update_payment' ? openUntil(row.paid_until) : null;
        return (
          <div key={row.id} className="flex flex-col gap-3 py-4 md:flex-row md:items-center md:gap-4">
            <div className="flex min-w-0 flex-1 items-start gap-3 md:items-center">
              <IconChip icon={CreditCard} tone="warn" />
              <p id={`${textId}-${row.id}`} className="min-w-0 text-sm text-ink">
                {row.payment_action === 'update_payment'
                  ? `The last automatic payment for ${toolNames(row)} did not go through.${
                      until ? ` Your tools stay open until at least ${until}.` : ''
                    }`
                  : `The automatic payment for ${toolNames(row)} has stopped. You can buy again or cancel in My account on the marketplace.`}
              </p>
            </div>
            <div className="flex shrink-0 flex-col gap-2 md:max-w-64 md:items-end">
              {row.payment_action === 'update_payment' ? (
                // aria-disabled, not disabled: the keyboard focus stays on the button.
                <Button
                  type="button"
                  aria-disabled={opening !== null}
                  aria-describedby={`${textId}-${row.id}`}
                  onClick={() => void openPaymentPage(row.id)}
                  className="cursor-pointer aria-disabled:cursor-not-allowed aria-disabled:opacity-50"
                >
                  {opening === row.id && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
                  Update payment method
                </Button>
              ) : (
                <a
                  href={`${marketplace}/account`}
                  target="_blank"
                  rel="noopener noreferrer"
                  aria-describedby={`${textId}-${row.id}`}
                  className={cn(buttonVariants({ variant: 'secondary' }))}
                >
                  Open My account
                </a>
              )}
              {notice?.id === row.id && <p className="text-[13px] text-ink-2 md:text-right">{notice.text}</p>}
            </div>
          </div>
        );
      })}
    </Card>
  );
}
