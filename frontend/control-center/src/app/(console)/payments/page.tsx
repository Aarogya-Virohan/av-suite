'use client';

import React, { Suspense, useCallback } from 'react';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import { RequirePermission } from '@/components/auth/RequirePermission';
import { Badge, Button, inputClass, PageHeader } from '@/components/ui/brand';
import { DataTable, type Column } from '@/components/ui/DataTable';
import { ErrorCard } from '@/components/ui/ErrorCard';
import { formatPaise } from '@/features/marketplace/money';
import { usePayments } from '@/features/payments/hooks';
import { NO_CLINIC, PAYMENT_STATUS_LABEL, PAYMENT_STATUS_TONE } from '@/features/payments/labels';
import { PaymentPanel } from '@/features/payments/PaymentPanel';
import { cn } from '@/lib/cn';
import { formatDateTime } from '@/lib/format';
import { errorMessage } from '@/lib/platform-api/errors';
import { PAGE_SIZE_MAX, PAYMENT_STATUSES, UI_PAGE_SIZE, type Payment, type PaymentStatus } from '@/lib/platform-api/types';

export default function PaymentsPage() {
  return (
    <RequirePermission permission="platform.payments.read">
      <Suspense>
        <Payments />
      </Suspense>
    </RequirePermission>
  );
}

function positiveInt(value: string | null, fallback: number, max = Number.MAX_SAFE_INTEGER): number {
  const n = Number(value);
  return Number.isInteger(n) && n >= 1 ? Math.min(n, max) : fallback;
}

const COLUMNS: Column<Payment>[] = [
  { key: 'date', header: 'Date', render: (p) => <span className="whitespace-nowrap">{formatDateTime(p.date)}</span> },
  {
    key: 'clinic',
    header: 'Clinic',
    render: (p) => (
      <div className="min-w-[180px] max-w-[280px]">
        <p className={p.clinic_name ? 'font-semibold text-ink' : 'text-muted'}>{p.clinic_name ?? NO_CLINIC}</p>
        <p className="text-xs text-muted">{p.plan_name}</p>
      </div>
    ),
  },
  {
    key: 'amount',
    header: 'Amount',
    render: (p) => (
      <div className="whitespace-nowrap tabular-nums">
        <p className="font-semibold text-ink">{formatPaise(p.amount_paise)}</p>
        {p.refunded_paise > 0 ? <p className="text-xs text-muted">{formatPaise(p.refunded_paise)} refunded</p> : null}
      </div>
    ),
  },
  {
    key: 'status',
    header: 'Status',
    render: (p) => (
      <Badge tone={PAYMENT_STATUS_TONE[p.status]} className="whitespace-nowrap">
        {PAYMENT_STATUS_LABEL[p.status]}
      </Badge>
    ),
  },
  {
    key: 'attention',
    header: 'Needs attention',
    render: (p) => (p.attention.length > 0 ? <p className="min-w-[200px] max-w-[320px] text-xs font-medium text-warn">{p.attention.map((a) => a.text).join(' ')}</p> : '-'),
  },
  {
    key: 'numbers',
    header: 'Invoice / Razorpay id',
    render: (p) => (
      <div className="whitespace-nowrap text-xs">
        <p className="text-ink-2">{p.invoice_number ?? '-'}</p>
        <p className="font-mono text-muted">{p.razorpay_payment_id}</p>
      </div>
    ),
  },
];

function Payments() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();

  // Filters and the open payment live in the URL, so they can be shared or reloaded.
  const clinic = searchParams.get('clinic') ?? '';
  const statusParam = searchParams.get('status');
  const status = PAYMENT_STATUSES.includes(statusParam as PaymentStatus) ? (statusParam as PaymentStatus) : undefined;
  const attention = searchParams.get('attention') === '1';
  const open = searchParams.get('open');
  const page = positiveInt(searchParams.get('page'), 1);
  const pageSize = positiveInt(searchParams.get('page_size'), UI_PAGE_SIZE, PAGE_SIZE_MAX);

  const setParams = useCallback(
    (changes: Record<string, string | number | undefined>) => {
      const next = new URLSearchParams(searchParams.toString());
      Object.entries(changes).forEach(([key, value]) => {
        if (value === undefined || value === '') next.delete(key);
        else next.set(key, String(value));
      });
      const query = next.toString();
      router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
    },
    [router, pathname, searchParams],
  );
  const onSearchChange = useCallback(
    (term: string) => {
      if (term.trim() !== clinic) setParams({ clinic: term.trim(), page: undefined });
    },
    [clinic, setParams],
  );
  const close = useCallback(() => setParams({ open: undefined }), [setParams]);

  const query = usePayments({ clinic: clinic || undefined, status, needs_attention: attention || undefined, page, page_size: pageSize });

  const columns: Column<Payment>[] = [
    ...COLUMNS,
    {
      key: 'open',
      header: '',
      render: (p) => (
        <Button type="button" variant="secondary" aria-label={`View the payment of ${p.clinic_name ?? NO_CLINIC}`} onClick={() => setParams({ open: p.id })}>
          View
        </Button>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Payments"
        subtitle="What clinics paid for AV Suite, and what was refunded."
        actions={
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2.5">
            <label className="flex h-10 cursor-pointer items-center gap-2 text-sm font-semibold text-ink-2">
              <input
                type="checkbox"
                checked={attention}
                onChange={(e) => setParams({ attention: e.target.checked ? 1 : undefined, page: undefined })}
                className="h-5 w-5 accent-grove"
              />
              Needs attention
            </label>
            <select
              aria-label="Filter by status"
              value={status ?? ''}
              onChange={(e) => setParams({ status: e.target.value, page: undefined })}
              className={cn(inputClass, 'w-auto')}
            >
              <option value="">All statuses</option>
              {PAYMENT_STATUSES.map((s) => (
                <option key={s} value={s}>
                  {PAYMENT_STATUS_LABEL[s]}
                </option>
              ))}
            </select>
          </div>
        }
      />

      {query.isError ? (
        <ErrorCard message={errorMessage(query.error, 'Could not load the payments.')} onRetry={() => query.refetch()} />
      ) : (
        <DataTable
          initialSearch={clinic}
          columns={columns}
          data={query.data?.data ?? []}
          isLoading={query.isLoading}
          emptyMessage={clinic || status || attention ? 'No payments match these filters.' : 'No payments yet'}
          searchPlaceholder="Search by clinic..."
          onSearchChange={onSearchChange}
          totalItems={query.data?.meta.total ?? 0}
          currentPage={page}
          pageSize={pageSize}
          onPageChange={(p) => setParams({ page: p === 1 ? undefined : p })}
          onPageSizeChange={(size) => setParams({ page_size: size === UI_PAGE_SIZE ? undefined : size, page: undefined })}
          onRowClick={(p) => setParams({ open: p.id })}
        />
      )}

      {open ? <PaymentPanel key={open} id={open} onClose={close} /> : null}
    </div>
  );
}
