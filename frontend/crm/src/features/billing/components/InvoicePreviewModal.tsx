'use client';

import React from 'react';
import { Invoice } from '../../../types/api';
import { usePatient, usePatientCaseId } from '../../patients/api';
import { useClinicSettings } from '../../settings/api';
import { downloadInvoicePdf, useInvoicePayments } from '../api';
import { formatDay, invoiceStatusLabel } from '../labels';
import { loadFailed } from './LoadError';
import { documentFileStem } from '../../../lib/download-name';
import { hasCapability } from '../../../config/permissions';
import { useAuthStore } from '../../../store';
import { formatMoney } from '../../../lib/money';
import { displayPhone } from '../../../lib/phone';
import { Download, Loader2, MessageSquare, Printer, X } from 'lucide-react';
import { toast } from 'sonner';
import { openWhatsApp } from '../../../components/ui/WhatsAppButton';
import { Badge, type BadgeTone, Button } from '../../../components/ui/brand';

interface InvoicePreviewModalProps {
  isOpen: boolean;
  onClose: () => void;
  invoice: Invoice | null;
  mode?: 'invoice' | 'receipt';
}

const money = (value: number | string | null | undefined) => formatMoney(value == null ? '0' : String(value));

const STATUS_TONE: Record<string, BadgeTone> = {
  paid: 'ok',
  partial: 'warn',
  unpaid: 'danger',
  overdue: 'danger',
  issued: 'info',
  draft: 'neutral',
  cancelled: 'neutral',
};

const METHOD_LABEL: Record<string, string> = {
  cash: 'Cash',
  upi: 'UPI',
  card: 'Card',
  bank_transfer: 'Bank transfer',
  insurance: 'Insurance',
  other: 'Other',
};

interface LineItem {
  description: string;
  quantity: number;
  unit_price: string | number;
  total_price: string | number;
}

/*
 * Every value on this document comes from the invoice, the patient or the
 * clinic settings. It previously printed a hardcoded clinic name
 * ("Aarogya Virohan Health Center"), a made-up address and phone, a fallback
 * phone number for patients without one, and an invented line item.
 * The clinic's address, contacts, registration number and GSTIN come from
 * the clinic profile (Settings); empty fields are left out (D-026).
 */

const percentText = (value: string | number | null | undefined) => {
  if (value == null || value === '') return null;
  const n = Number(value);
  return Number.isFinite(n) ? `${Number(n.toFixed(2))}%` : null;
};
export function InvoicePreviewModal({ isOpen, onClose, invoice, mode = 'invoice' }: InvoicePreviewModalProps) {
  // The phone (for WhatsApp and the "Billed To" block) is read from the one patient.
  const { data: patient } = usePatient(invoice?.patient_id ?? '', isOpen && hasCapability('patients.view'));
  const authClinic = useAuthStore((s) => s.clinic);
  const caseId = usePatientCaseId();
  const { data: clinicSettings } = useClinicSettings(!authClinic && hasCapability('settings.view'));
  const clinic = authClinic || clinicSettings;
  const isReceipt = mode === 'receipt';
  // A receipt must say how and when the money came in (Decisions.md L-30).
  const paymentsQuery = useInvoicePayments(invoice?.id, isOpen && isReceipt);
  const { data: invoicePayments = [], isLoading: isLoadingPayments } = paymentsQuery;

  const [downloading, setDownloading] = React.useState(false);
  const [receiptBusy, setReceiptBusy] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (!isOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [isOpen, onClose]);

  if (!isOpen || !invoice) return null;

  const patientName =
    invoice.patient_name?.trim() ||
    (patient ? `${patient.first_name} ${patient.last_name}` : 'Unnamed patient');
  const clinicName = clinic?.name || 'Clinic';
  // "ADP-000003"; empty until the patient has loaded (then the line is left out).
  const patientIdText = patient ? caseId(patient.display_number) : '';
  const filled = (v: string | null | undefined) => (v && v.trim() ? v.trim() : null);
  // "12 MG Road, Sector 18, Noida, Uttar Pradesh 201301"
  const place = [filled(clinic?.city), filled(clinic?.state)].filter(Boolean).join(', ');
  const placeWithPin = [place, filled(clinic?.pincode)].filter(Boolean).join(' ');
  const clinicAddress = [filled(clinic?.address_line), placeWithPin].filter(Boolean).join(', ');
  const clinicContacts = [displayPhone(clinic?.phone), clinic?.email].filter((v) => v && String(v).trim()).join(' · ');
  const discountPct = percentText(invoice.discount_percent);
  const taxPct = percentText(invoice.tax_percent);

  const items: LineItem[] = (invoice.items as LineItem[] | undefined)?.length
    ? (invoice.items as LineItem[])
    : ((invoice.line_items as unknown as LineItem[] | undefined) ?? []);

  const isCancelled = invoice.status === 'cancelled';
  // Nothing is due on a cancelled invoice (same as the PDF, BT-B2).
  const balance = isCancelled ? 0 : Number(invoice.total_amount || 0) - Number(invoice.paid_amount || 0);
  const docTitle = isReceipt ? 'Payment Receipt' : 'Invoice';

  // D-043: one receipt per payment, with its own RCP number. Payments made
  // before 27 Nov 2026 have none; their receipt keeps the invoice number.
  const downloadReceipt = async (paymentId: string, receiptNumber: string | null | undefined) => {
    setReceiptBusy(paymentId);
    try {
      await downloadInvoicePdf(invoice.id, patientName, receiptNumber || invoice.invoice_number, 'receipt', paymentId);
    } catch {
      toast.error('Could not download the receipt PDF. Please try again.');
    } finally {
      setReceiptBusy(null);
    }
  };

  // The server renders the real PDF with the same content (D-027, L-41).
  // Resolves to the saved file name, or null when the download failed.
  const downloadPdf = async (): Promise<string | null> => {
    setDownloading(true);
    try {
      return await downloadInvoicePdf(invoice.id, patientName, invoice.invoice_number, isReceipt ? 'receipt' : 'invoice');
    } catch {
      toast.error(`Could not download the ${isReceipt ? 'receipt' : 'invoice'} PDF. Please try again.`);
      return null;
    } finally {
      setDownloading(false);
    }
  };

  // The browser uses the page title as the PDF file name, so it is set for the
  // print and restored after (C-20).
  const printOrSave = () => {
    const previous = document.title;
    document.title = documentFileStem(patientName, invoice.invoice_number);
    const restore = () => {
      document.title = previous;
      window.removeEventListener('afterprint', restore);
    };
    window.addEventListener('afterprint', restore);
    window.print();
  };

  // CRM-5: wa.me with a prefilled text + the PDF downloaded in the same click,
  // so staff attach it in WhatsApp. No public link until DPDP consent (L-4).
  // wa.me opens first (sync, so the popup is not blocked), then the download.
  const sendOnWhatsApp = () => {
    const lines = [
      `Hi ${patientName},`,
      ...(patientIdText ? [`Patient ID: ${patientIdText}`] : []),
      '',
      `${isReceipt ? 'Payment receipt' : 'Invoice'} ${invoice.invoice_number} from ${clinicName}`,
      `Total: ${money(invoice.total_amount)}`,
      `Paid: ${money(invoice.paid_amount)}`,
    ];
    if (isCancelled) lines.push('This invoice is cancelled. No amount is due.');
    if (!isReceipt && balance > 0) lines.push(`Balance due: ${money(balance)}`);
    lines.push('', `The ${isReceipt ? 'receipt' : 'invoice'} PDF is attached.`, '', 'Thank you.');
    openWhatsApp(patient?.phone, patientName, lines.join('\n'), clinicName);
    void downloadPdf().then((saved) => saved && toast.info(`PDF downloaded. Attach ${saved} in WhatsApp.`));
  };

  return (
    <div
      // Top-aligned and scrollable: a centred flex box cut off the toolbar
      // (Print and Close) when the document was taller than the screen (C-13).
      className="fixed inset-0 z-50 overflow-y-auto bg-midnight/60 p-2 backdrop-blur-xs sm:p-4 sm:py-8"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      role="dialog"
      aria-modal="true"
      aria-label={`${docTitle} ${invoice.invoice_number}`}
    >
      <div className="mx-auto w-full max-w-2xl space-y-5 rounded-2xl border border-line bg-card p-4 shadow-2xl sm:p-6 dark:border-slate-800 dark:bg-slate-900">
        {/* Header Actions (not printed) */}
        <div className="no-print sticky -top-4 z-10 -mx-4 -mt-4 flex flex-col gap-3 rounded-t-2xl border-b border-line bg-card px-4 py-3 sm:-top-8 sm:-mx-6 sm:-mt-6 sm:px-6 sm:py-4 dark:bg-slate-900">
          {/* Title and X share the first line, the buttons have the second (LIVE-E4). */}
          <div className="flex min-w-0 items-start justify-between gap-2">
            <h2 className="min-w-0 self-center font-display text-base font-bold text-ink sm:text-lg">
              {docTitle} · {invoice.invoice_number}
            </h2>
            <button
              onClick={onClose}
              aria-label="Close"
              className="shrink-0 cursor-pointer rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-slate-100 hover:text-ink max-md:p-2.5"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="secondary"
              onClick={sendOnWhatsApp}
              disabled={!patient?.phone || downloading}
              title={
                patient?.phone
                  ? 'Opens WhatsApp with a message and downloads the PDF. Attach the PDF in WhatsApp.'
                  : 'No phone number on this patient'
              }
            >
              <MessageSquare className="h-4 w-4" />
              <span>WhatsApp</span>
            </Button>
            <Button variant="secondary" onClick={printOrSave} title="Print this page" aria-label="Print">
              <Printer className="h-4 w-4" />
              <span className="hidden sm:inline">Print</span>
            </Button>
            <Button onClick={() => void downloadPdf()} disabled={downloading} title={`Download the ${isReceipt ? 'receipt' : 'invoice'} as a PDF file`}>
              {downloading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}
              <span><span className="hidden sm:inline">Download </span>PDF</span>
            </Button>
          </div>
        </div>

        {/* Printable document */}
        <div className="print-area space-y-6 overflow-x-auto rounded-xl border border-line bg-white p-4 sm:p-8 font-sans text-xs text-[#141a33]">
          <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3 border-b-2 border-[#0b1238] pb-4">
            <div className="flex min-w-0 flex-1 basis-40 items-center gap-3">
              {clinic?.branding_logo_url && (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={clinic.branding_logo_url} alt="" className="h-12 w-12 rounded object-contain" />
              )}
              <div>
                <h1 className="font-display text-xl font-extrabold tracking-tight text-[#0b1238]">{clinicName}</h1>
                {clinicAddress && <p className="mt-0.5 text-[#5d6380]">{clinicAddress}</p>}
                {clinicContacts && <p className="text-[#5d6380]">{clinicContacts}</p>}
                {(clinic?.registration_number || clinic?.gstin) && (
                  <p className="text-[#5d6380]">
                    {clinic?.registration_number && <span>Reg. No. {clinic.registration_number}</span>}
                    {clinic?.registration_number && clinic?.gstin && <span> · </span>}
                    {clinic?.gstin && <span>GSTIN {clinic.gstin}</span>}
                  </p>
                )}
              </div>
            </div>
            <div className="ml-auto text-right">
              <span className="block font-display text-lg font-extrabold uppercase text-[#0b1238]">
                {isReceipt ? 'Receipt' : 'Invoice'}
              </span>
              <span className="whitespace-nowrap font-mono text-[#5d6380]">Ref: {invoice.invoice_number}</span>
            </div>
          </div>

          {isCancelled && (
            <p className="rounded border-2 border-[#141a33] px-4 py-2 text-sm">
              <strong className="mr-3 tracking-[0.12em]">CANCELLED</strong>
              This invoice is cancelled. No amount is due.
            </p>
          )}

          <div className="grid grid-cols-2 gap-4 rounded-lg bg-[#f6f2ea] p-4">
            <div className="min-w-0">
              <p className="text-[10px] font-bold uppercase tracking-wider text-[#767b93]">Billed To</p>
              <p className="mt-0.5 text-sm font-bold [overflow-wrap:anywhere]">{patientName}</p>
              {patientIdText && (
                <p className="text-[#5d6380]">
                  Patient ID <span className="whitespace-nowrap font-mono font-semibold text-[#0b1238]">{patientIdText}</span>
                </p>
              )}
              {patient?.phone && <p className="text-[#5d6380]">{displayPhone(patient.phone)}</p>}
            </div>
            <div className="space-y-1 text-right">
              <p>
                <span className="text-[#5d6380]">Date: </span>
                {formatDay(invoice.issue_date)}
              </p>
              {/* A due date means nothing on a receipt for money already received. */}
              {invoice.due_date && !isReceipt && (
                <p>
                  <span className="text-[#5d6380]">Due: </span>
                  {formatDay(invoice.due_date)}
                </p>
              )}
              <p>
                <span className="text-[#5d6380]">Status: </span>
                <Badge tone={STATUS_TONE[invoice.status] ?? 'neutral'} className="whitespace-nowrap">
                  {invoiceStatusLabel(invoice.status)}
                </Badge>
              </p>
            </div>
          </div>

          <table className="w-full border-collapse text-left">
            <thead>
              <tr className="border-b border-[#ebe5d8] bg-[#f6f2ea]">
                <th className="p-2.5 text-[10px] font-bold uppercase text-[#5d6380]">Description</th>
                <th className="p-2.5 text-right text-[10px] font-bold uppercase text-[#5d6380]">Qty</th>
                <th className="p-2.5 text-right text-[10px] font-bold uppercase text-[#5d6380]">Rate</th>
                <th className="p-2.5 text-right text-[10px] font-bold uppercase text-[#5d6380]">Amount</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#f1ece2]">
              {items.length > 0 ? (
                items.map((item, i) => (
                  <tr key={i}>
                    <td className="p-2.5 font-medium">{item.description}</td>
                    <td className="p-2.5 text-right tabular-nums">{item.quantity}</td>
                    <td className="p-2.5 text-right tabular-nums">{money(item.unit_price)}</td>
                    <td className="p-2.5 text-right font-semibold tabular-nums">{money(item.total_price)}</td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td className="p-2.5 italic text-[#767b93]" colSpan={4}>
                    No line items recorded on this invoice.
                  </td>
                </tr>
              )}
              <tr>
                <td className="p-2.5 text-[#5d6380]" colSpan={3}>
                  Subtotal
                </td>
                <td className="p-2.5 text-right tabular-nums">{money(invoice.subtotal)}</td>
              </tr>
              {Number(invoice.discount_amount || 0) > 0 && (
                <tr>
                  <td className="p-2.5 text-[#5d6380]" colSpan={3}>
                    Discount{discountPct ? ` (${discountPct})` : ''}
                  </td>
                  <td className="p-2.5 text-right tabular-nums text-[#5d6380]">- {money(invoice.discount_amount)}</td>
                </tr>
              )}
              {Number(invoice.tax_amount || 0) > 0 && (
                <tr>
                  <td className="p-2.5 text-[#5d6380]" colSpan={3}>
                    Tax{taxPct ? ` (${taxPct})` : ''}
                  </td>
                  <td className="p-2.5 text-right tabular-nums text-[#5d6380]">{money(invoice.tax_amount)}</td>
                </tr>
              )}
              <tr className="border-t-2 border-[#ebe5d8] bg-[#f6f2ea] text-sm font-extrabold">
                <td className="p-3" colSpan={3}>
                  Total
                </td>
                <td className="p-3 text-right tabular-nums text-[#15623f]">{money(invoice.total_amount)}</td>
              </tr>
              {isReceipt || Number(invoice.paid_amount || 0) > 0 ? (
                <>
                  <tr>
                    <td className="p-2.5 font-semibold" colSpan={3}>
                      Paid
                    </td>
                    <td className="p-2.5 text-right font-semibold tabular-nums">{money(invoice.paid_amount)}</td>
                  </tr>
                  {balance > 0 && (
                    <tr>
                      <td className="p-2.5 font-semibold text-[#b03a2e]" colSpan={3}>
                        Balance due
                      </td>
                      <td className="p-2.5 text-right font-semibold tabular-nums text-[#b03a2e]">
                        {formatMoney(balance.toFixed(2))}
                      </td>
                    </tr>
                  )}
                </>
              ) : null}
            </tbody>
          </table>

          {isReceipt && (
            <div className="space-y-2">
              <p className="text-[10px] font-bold uppercase tracking-wider text-[#767b93]">Payments received</p>
              {isLoadingPayments ? (
                <p className="text-[#767b93]">Loading payments...</p>
              ) : loadFailed(paymentsQuery) ? (
                <p role="alert" className="text-[#454b66]">
                  Could not load payments.{' '}
                  <button
                    type="button"
                    onClick={() => void paymentsQuery.refetch()}
                    className="cursor-pointer font-semibold text-[#1b4a54] underline max-md:min-h-10 print:hidden"
                  >
                    Try again
                  </button>
                </p>
              ) : invoicePayments.length === 0 ? (
                <p className="italic text-[#767b93]">No payments recorded against this invoice.</p>
              ) : (
                <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left">
                  <thead>
                    <tr className="border-b border-[#ebe5d8]">
                      <th className="p-2 text-[10px] font-bold uppercase text-[#5d6380]">Date</th>
                      <th className="p-2 text-[10px] font-bold uppercase text-[#5d6380]">Mode</th>
                      <th className="p-2 text-[10px] font-bold uppercase text-[#5d6380]">Reference</th>
                      <th className="p-2 text-right text-[10px] font-bold uppercase text-[#5d6380]">Amount</th>
                      <th className="p-2 text-right text-[10px] font-bold uppercase text-[#5d6380] print:hidden">Receipt</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#f1ece2]">
                    {[...invoicePayments]
                      .sort((a, b) => String(a.payment_date).localeCompare(String(b.payment_date)))
                      .map((p) => (
                        <tr key={p.id}>
                          <td className="p-2">{formatDay(p.payment_date)}</td>
                          <td className="p-2">{METHOD_LABEL[p.payment_method] ?? p.payment_method}</td>
                          <td className="p-2 font-mono text-[11px]">{p.transaction_reference || '-'}</td>
                          <td className="p-2 text-right tabular-nums">
                            {p.status === 'voided' ? (
                              <>
                                <s>{money(p.amount)}</s> <span className="font-semibold">Voided</span>
                              </>
                            ) : (
                              money(p.amount)
                            )}
                          </td>
                          <td className="p-2 text-right print:hidden">
                            <button
                              type="button"
                              onClick={() => downloadReceipt(p.id, p.receipt_number)}
                              disabled={receiptBusy !== null}
                              aria-label={`Download receipt ${p.receipt_number || invoice.invoice_number}`}
                              className="inline-flex cursor-pointer items-center gap-1 whitespace-nowrap rounded-md border border-[#ebe5d8] px-2 py-1 font-mono max-md:min-h-10 text-[11px] text-[#1b4a54] hover:bg-[#f6f3ec] disabled:cursor-wait disabled:opacity-60"
                            >
                              {receiptBusy === p.id ? <Loader2 className="h-3 w-3 animate-spin" /> : <Download className="h-3 w-3" />}
                              {p.receipt_number || invoice.invoice_number}
                            </button>
                          </td>
                        </tr>
                      ))}
                  </tbody>
                </table>
                </div>
              )}
            </div>
          )}

          {invoice.notes && (
            <p className="rounded-lg border border-[#ebe5d8] p-3 text-[#454b66]">
              <span className="font-semibold">Notes: </span>
              {invoice.notes}
            </p>
          )}

          {/* Round 4 (27 Nov 2026): same signatory line as the PDF, text only. */}
          <div className="flex items-end justify-between border-t border-[#ebe5d8] pt-8 text-[11px] text-[#767b93]">
            <p>Thank you for visiting {clinicName}.</p>
            <div className="w-48 text-center">
              <p className="mb-8 text-[#454b66]">For {clinicName}</p>
              <div className="border-t border-black" />
              {clinic?.authorised_person && <p className="mt-1 font-bold text-black">{clinic.authorised_person}</p>}
              <p>Authorised signatory</p>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
