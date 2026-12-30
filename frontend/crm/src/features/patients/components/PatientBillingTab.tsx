'use client';

import React from 'react';
import { Loader2 } from 'lucide-react';
import { useInvoices } from '../../billing/api';
import { LoadError, loadFailed } from '../../billing/components/LoadError';
import { formatDay, invoiceStatusLabel } from '../../billing/labels';
import type { Invoice, InvoiceStatus } from '../../../types/api';
import { Badge, type BadgeTone, Card } from '../../../components/ui/brand';
import { formatMoney } from '../../../lib/money';
import { cardTable } from '../../../components/ui/card-table';
import { cn } from '../../../lib/cn';
import { hasCapability, usePermissionSubscription } from '../../../config/permissions';

const TONE: Record<InvoiceStatus, BadgeTone> = {
  paid: 'ok',
  partial: 'warn',
  unpaid: 'danger',
  overdue: 'danger',
  issued: 'info',
  draft: 'neutral',
  cancelled: 'neutral',
};
const money = (v: number | string | null | undefined) => formatMoney(v == null ? '0' : String(v));

/** Replaces the "Not implemented yet" placeholder with this patient's real invoices. */
export function PatientBillingTab({ patientId }: { patientId: string }) {
  usePermissionSubscription(); // see Decisions.md D-013
  const canView = hasCapability('invoices.view');
  // Asked for this patient only: filtering the clinic's first page missed
  // older patients' invoices once the clinic had more than 100.
  const query = useInvoices(canView, { patientId });
  const { data: invoices = [], isLoading } = query;
  const mine = (invoices as Invoice[])
    .filter((inv) => inv.patient_id === patientId)
    .sort((a, b) => String(b.issue_date).localeCompare(String(a.issue_date)));

  if (!canView) {
    return <Card className="p-6 text-sm text-muted">You do not have permission to view invoices.</Card>;
  }
  if (isLoading) {
    return (
      <Card className="flex items-center gap-2 p-6 text-sm text-muted">
        <Loader2 className="h-4 w-4 animate-spin text-grove" /> Loading invoices...
      </Card>
    );
  }

  // No "0.00" and no empty list when the answer is missing (BT-B9).
  if (loadFailed(query)) return <LoadError things="invoices" onRetry={query.refetch} />;

  const balanceDue = Math.round(
    mine
      .filter((inv) => inv.status !== 'cancelled')
      .reduce((sum, inv) => sum + (Number(inv.total_amount || 0) - Number(inv.paid_amount || 0)), 0) * 100,
  ) / 100;

  return (
    <Card className="overflow-hidden">
      <div className="flex items-center justify-between border-b border-line px-5 py-4">
        <h3 className="font-display text-base font-bold text-ink">Invoices</h3>
        <span className="text-sm text-muted">
          Balance due: <strong className={balanceDue > 0 ? 'text-danger' : 'text-ink'}>{formatMoney(balanceDue.toFixed(2))}</strong>
        </span>
      </div>
      {mine.length === 0 ? (
        <p className="p-8 text-center text-sm text-muted">No invoices for this patient yet.</p>
      ) : (
        <div className="overflow-x-auto">
          <table role="table" className={cn('w-full border-collapse text-left text-sm', cardTable.table)}>
            <thead role="rowgroup" className={cardTable.thead}>
              <tr role="row" className="border-b border-line bg-canvas/60">
                {['Invoice', 'Date', 'Total', 'Paid', 'Status'].map((h) => (
                  <th key={h} role="columnheader" className="px-5 py-3 text-[11px] font-semibold uppercase tracking-[0.08em] text-muted">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody role="rowgroup" className={cn('divide-y divide-line-soft', cardTable.tbody)}>
              {mine.map((inv) => (
                <tr key={inv.id} role="row" className={cardTable.row}>
                  <td role="cell" className={cn('px-5 py-3 font-semibold text-ink', cardTable.cell)}>
                    <div className={cardTable.value}>{inv.invoice_number}</div>
                  </td>
                  <td role="cell" data-label="Date" className={cn('px-5 py-3 text-ink-2', cardTable.cell, cardTable.cellLabel)}>
                    <div className={cardTable.value}>{formatDay(inv.issue_date) ?? '-'}</div>
                  </td>
                  <td role="cell" data-label="Total" className={cn('px-5 py-3 tabular-nums text-ink-2', cardTable.cell, cardTable.cellLabel)}>
                    <div className={cardTable.value}>{money(inv.total_amount)}</div>
                  </td>
                  <td role="cell" data-label="Paid" className={cn('px-5 py-3 font-semibold tabular-nums text-ink', cardTable.cell, cardTable.cellLabel)}>
                    <div className={cardTable.value}>{money(inv.paid_amount)}</div>
                  </td>
                  <td role="cell" data-label="Status" className={cn('px-5 py-3', cardTable.cell, cardTable.cellLabel)}>
                    <div className={cardTable.value}>
                      <Badge tone={TONE[inv.status] ?? 'neutral'} className="whitespace-nowrap">
                        {invoiceStatusLabel(inv.status)}
                      </Badge>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
