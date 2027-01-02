'use client';

import React from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useController, useForm, useFieldArray } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { toast } from 'sonner';
import { Plus, Trash2, Loader2 } from 'lucide-react';
import { SlideOver } from '../../../components/ui/SlideOver';
import { invoiceFormSchema, InvoiceFormValues } from '../../../lib/schemas';
// The invoice number is assigned by the backend (per clinic, INV-0001,
// INV-0002, ...) and any number sent by the client is ignored, so the form
// has no number field. The number is shown after the invoice is created.
import { useCreateInvoice, usePackages, type InvoiceCreatePayload } from '../api';
import { PatientSearchField } from '../../patients/components/PatientSearchField';
import { FEE_ITEMS_KEY, useFeeItems, feeCategoryLabel } from '../../settings/feeItems';
import { hasCapability, usePermissionSubscription } from '../../../config/permissions';
import { Button, FieldLabel, inputClass } from '../../../components/ui/brand';
import { formatMoney } from '../../../lib/money';
import { localToday } from '../../../lib/datetime';
import { cn } from '../../../lib/cn';
import { DISCOUNT_NEEDS_PERMISSION, DISCOUNT_REASON_THRESHOLD, discountProblem, needsDiscountReason } from '../discountReason';
import { loadFailed } from './LoadError';

interface CreateInvoiceSlideOverProps {
  isOpen: boolean;
  onClose: () => void;
}

const errorText = 'mt-1.5 text-xs font-medium text-danger';
const smallInput =
  'h-9 w-full rounded-lg border border-line bg-card px-2.5 text-sm text-ink placeholder:text-slate-400 focus:border-grove focus:outline-none focus:ring-2 focus:ring-grove/15';

/** Number from a form value; empty or invalid counts as 0 so totals never show NaN. */
const num = (v: unknown) => {
  const n = typeof v === 'number' ? v : Number(v);
  return Number.isFinite(n) ? n : 0;
};
/** Round to paise to avoid float artefacts like 0.1 + 0.2. */
const paise = (n: number) => Math.round(n * 100) / 100;
const rupees = (n: number) => formatMoney(paise(n).toFixed(2));
type AdjustMode = 'amount' | 'percent';

/** Tax field on new invoices. Off until the founders decide on GST (D-030). */
const SHOW_TAX = false;

/** Small ₹ / % switch for discount and tax (C-16). */
function ModeSwitch({ mode, onChange, label }: { mode: AdjustMode; onChange: (m: AdjustMode) => void; label: string }) {
  return (
    <span role="group" aria-label={`${label} in rupees or percent`} className="inline-flex overflow-hidden rounded-md border border-line text-[10px] font-bold">
      {(['amount', 'percent'] as const).map((m) => (
        <button
          key={m}
          type="button"
          aria-pressed={mode === m}
          onClick={() => onChange(m)}
          className={cn('cursor-pointer px-1.5 py-0.5 transition-colors max-md:min-h-10 max-md:min-w-10 max-md:text-xs', mode === m ? 'bg-grove text-white' : 'bg-card text-muted hover:text-ink')}
        >
          {m === 'amount' ? '₹' : '%'}
        </button>
      ))}
    </span>
  );
}

const toNumberOrUndefined = (v: unknown) => (v === '' || v == null ? undefined : Number(v));

const emptyItem = () => ({ description: '', quantity: 1, unit_price: undefined as unknown as number, total_price: 0 });

/*
 * Fixes:
 * - Started with an invented "Physical Therapy Session Rs 1,000" line and new
 *   lines at Rs 500; lines now start empty and must be filled in.
 * - Patient default was read before patients loaded (form held '' while the
 *   dropdown showed a name) and no error was shown; now an explicit choice.
 * - Dates were UTC (yesterday before 5:30 am IST); due date can no longer be
 *   before the issue date; discount cannot exceed the subtotal.
 * - Totals were float maths and showed "NaN" when a field was cleared.
 */
export function CreateInvoiceSlideOver({ isOpen, onClose }: CreateInvoiceSlideOverProps) {
  usePermissionSubscription(); // see Decisions.md D-013
  const queryClient = useQueryClient();
  const createInvoice = useCreateInvoice();
  // Packages from the clinic's catalogue can be added as a ready line (C-15).
  const seesPackages = isOpen && hasCapability('packages.view');
  const packagesQuery = usePackages(seesPackages);
  const packages = packagesQuery.data ?? [];
  const activePackages = packages.filter((p) => p.status === 'active');
  // Clinic fee list from Settings (CRM-2). Same capability as this form.
  const seesFees = isOpen && hasCapability('invoices.create');
  const feeQuery = useFeeItems(seesFees);
  const feeItems = feeQuery.data ?? [];
  const failedLists = [
    ...(seesFees && loadFailed(feeQuery) ? [{ name: 'the fee list', retry: feeQuery.refetch }] : []),
    ...(seesPackages && loadFailed(packagesQuery) ? [{ name: 'the packages', retry: packagesQuery.refetch }] : []),
  ];
  // Discount and tax can be typed in rupees or percent (C-16). A percent is
  // sent as discount_percent / tax_percent and the server works out the rupee
  // amount, so the invoice keeps the percent for printing (D-026).
  const [discountMode, setDiscountMode] = React.useState<AdjustMode>('amount');
  const [taxMode, setTaxMode] = React.useState<AdjustMode>('amount');
  const [discountPct, setDiscountPct] = React.useState('');
  const [taxPct, setTaxPct] = React.useState('');
  // A discount above 20% needs a written reason; the server rejects it
  // otherwise and keeps the reason in the audit log (PR B).
  const [discountReason, setDiscountReason] = React.useState('');
  const [discountReasonError, setDiscountReasonError] = React.useState('');

  const freshValues = (): InvoiceFormValues => ({
    patient_id: '',
    issue_date: localToday(),
    due_date: localToday(),
    subtotal: 0,
    discount_amount: 0,
    tax_amount: 0,
    total_amount: 0,
    notes: '',
    items: [emptyItem()],
  });

  const {
    register,
    handleSubmit,
    control,
    watch,
    reset,
    setError,
    formState: { errors },
  } = useForm<InvoiceFormValues>({
    resolver: zodResolver(invoiceFormSchema),
    defaultValues: freshValues(),
  });

  // Registered here, ahead of the fields below, so that a missing patient is
  // the first error to take the focus.
  const { field: patientField } = useController({ control, name: 'patient_id' });

  React.useEffect(() => {
    if (isOpen) {
      reset(freshValues());
      setDiscountMode('amount');
      setTaxMode('amount');
      setDiscountPct('');
      setTaxPct('');
      setDiscountReason('');
      setDiscountReasonError('');
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen, reset]);

  const { fields, append, remove, update } = useFieldArray({ control, name: 'items' });

  const items = watch('items') || [];
  const issueDate = watch('issue_date');

  const lineTotal = (i: number) => paise(num(items[i]?.quantity || 1) * num(items[i]?.unit_price));
  const subtotal = paise(items.reduce((acc, _item, i) => acc + lineTotal(i), 0));
  const discountAmount =
    discountMode === 'percent' ? paise((subtotal * Math.min(100, num(discountPct))) / 100) : num(watch('discount_amount'));
  // Tax in percent applies to the amount after discount.
  const taxAmount = taxMode === 'percent' ? paise((Math.max(0, subtotal - discountAmount) * num(taxPct)) / 100) : num(watch('tax_amount'));

  const addPackage = (packageId: string) => {
    const pkg = activePackages.find((p) => p.id === packageId);
    if (!pkg) return;
    const line = {
      description: `${pkg.name} (${pkg.total_sessions} sessions)`,
      quantity: 1,
      unit_price: Number(pkg.price),
      total_price: Number(pkg.price),
    };
    putLine(line);
  };

  // Fill the empty starting line instead of leaving a blank one behind.
  const putLine = (line: InvoiceFormValues['items'][number]) => {
    const first = items[0];
    if (items.length === 1 && !first?.description?.trim() && !num(first?.unit_price)) update(0, line);
    else append(line);
  };

  const addFeeItem = (feeId: string) => {
    const fee = feeItems.find((f) => f.id === feeId);
    if (!fee) return;
    const price = Number(fee.default_price);
    putLine({ description: fee.name, quantity: 1, unit_price: price, total_price: price, fixed_price: !fee.price_editable, fee_item_id: fee.id });
  };
  const totalAmount = paise(Math.max(0, subtotal - discountAmount + taxAmount));
  const reasonNeeded = needsDiscountReason({
    mode: discountMode,
    percent: num(discountPct),
    amount: discountAmount,
    subtotal,
  });

  // Told while typing, not only on save (LIVE-D9, LIVE-D23). The server checks both again.
  const discountError = discountProblem({ mode: discountMode, percent: discountPct, amount: discountAmount, subtotal });
  const needsPermission = reasonNeeded && !discountError && !hasCapability('invoices.discount_override');
  const discountInputId = discountMode === 'percent' ? 'inv-discount-pct' : 'inv-discount';

  const onSubmit = async (values: InvoiceFormValues) => {
    if (discountError || needsPermission) {
      document.getElementById(discountInputId)?.focus();
      return;
    }
    if (discountAmount > subtotal) {
      setError('discount_amount', { message: 'Discount cannot be more than the subtotal' });
      return;
    }
    const pctProblem = (mode: AdjustMode, raw: string) =>
      mode === 'percent' && (raw.trim() === '' || num(raw) < 0 || num(raw) > 100);
    if (pctProblem(discountMode, discountPct) || pctProblem(taxMode, taxPct)) {
      setError('discount_amount', { message: 'Percent must be between 0 and 100' });
      return;
    }
    if (values.due_date && values.due_date < values.issue_date) {
      setError('due_date', { message: 'Due date cannot be before the issue date' });
      return;
    }
    const reason = discountReason.trim();
    if (reasonNeeded && !reason) {
      setDiscountReasonError(`Add a reason for a discount above ${DISCOUNT_REASON_THRESHOLD}%`);
      document.getElementById('inv-discount-reason')?.focus();
      return;
    }
    try {
      const { discount_amount: _d, tax_amount: _t, ...rest } = values;
      const pct = (raw: string) => (Math.round(num(raw) * 100) / 100).toFixed(2);
      const payload: InvoiceCreatePayload = {
        ...rest,
        // In percent mode only the percent is sent; the server computes the amount.
        ...(discountMode === 'percent' ? { discount_percent: pct(discountPct) } : { discount_amount: paise(discountAmount) }),
        ...(taxMode === 'percent' ? { tax_percent: pct(taxPct) } : { tax_amount: paise(taxAmount) }),
        // Sent only when required, so a reason typed for a larger discount
        // and then left behind after lowering it is not stored.
        ...(reasonNeeded ? { discount_reason: reason } : {}),
        subtotal,
        total_amount: totalAmount,
        items: values.items.map((i) => ({
          quantity: i.quantity,
          description: i.description.trim(),
          unit_price: paise(num(i.unit_price)),
          total_price: paise(num(i.quantity || 1) * num(i.unit_price)),
          ...(i.fee_item_id ? { fee_item_id: i.fee_item_id } : {}),
        })),
      };
      const created = await createInvoice.mutateAsync(payload);
      const number = typeof created?.invoice_number === 'string' ? created.invoice_number : null;
      toast.success(number ? `Invoice ${number} created` : 'Invoice created successfully');
      onClose();
    } catch (err: any) {
      console.error(err);
      toast.error(err?.message || 'Failed to create invoice');
      // A fixed fee may have changed while this form was open.
      queryClient.invalidateQueries({ queryKey: FEE_ITEMS_KEY });
    }
  };

  return (
    <SlideOver isOpen={isOpen} onClose={onClose} title="Create Invoice" subtitle="Generate invoice for patient services">
      <form onSubmit={handleSubmit(onSubmit)} className="space-y-6" noValidate>
        <div>
          <PatientSearchField
            id="inv-patient"
            label="Patient *"
            value={patientField.value}
            onChange={patientField.onChange}
            onBlur={patientField.onBlur}
            buttonRef={patientField.ref}
            error={errors.patient_id?.message}
          />
          <p className="mt-1.5 text-xs text-muted">The invoice number is assigned automatically when the invoice is created.</p>
        </div>

        <div className="grid grid-cols-[repeat(auto-fit,minmax(8.75rem,1fr))] gap-4">
          <div>
            <FieldLabel htmlFor="inv-issue">Issue Date *</FieldLabel>
            <input id="inv-issue" {...register('issue_date')} type="date" max={localToday()} aria-invalid={Boolean(errors.issue_date)} className={cn(inputClass, errors.issue_date && 'border-danger')} />
            {errors.issue_date && <p className={errorText}>{errors.issue_date.message}</p>}
          </div>
          <div>
            <FieldLabel htmlFor="inv-due">Due Date</FieldLabel>
            <input
              id="inv-due"
              {...register('due_date')}
              type="date"
              min={issueDate || undefined}
              className={cn(inputClass, errors.due_date && 'border-danger')}
            />
            {errors.due_date && <p className={errorText}>{errors.due_date.message}</p>}
          </div>
        </div>

        {/* Line items */}
        <div className="space-y-3">
          <div className="flex items-center justify-between gap-2 border-b border-line pb-2">
            <h4 className="text-xs font-bold uppercase tracking-wider text-grove">Line Items</h4>
            <div className="flex flex-wrap items-center justify-end gap-2 sm:gap-3">
            {feeItems.length > 0 && (
              <select
                aria-label="Add a fee item from the fee list"
                value=""
                onChange={(e) => addFeeItem(e.target.value)}
                className="h-8 max-md:h-10 max-w-[180px] cursor-pointer rounded-lg border border-line bg-card px-2 text-xs font-semibold text-ink-2 transition-colors hover:border-grove focus:border-grove focus:outline-none"
              >
                <option value="">+ Add fee item…</option>
                {feeItems.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.name} · {rupees(Number(f.default_price))} ({feeCategoryLabel(f.category)})
                  </option>
                ))}
              </select>
            )}
            {activePackages.length > 0 && (
              <select
                aria-label="Add a package from the catalogue"
                value=""
                onChange={(e) => addPackage(e.target.value)}
                className="h-8 max-md:h-10 max-w-[180px] cursor-pointer rounded-lg border border-line bg-card px-2 text-xs font-semibold text-ink-2 transition-colors hover:border-grove focus:border-grove focus:outline-none"
              >
                <option value="">+ Add package…</option>
                {activePackages.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} · {rupees(Number(p.price))}
                  </option>
                ))}
              </select>
            )}
            <button
              type="button"
              onClick={() => append(emptyItem())}
              className="flex cursor-pointer items-center gap-1 whitespace-nowrap text-xs font-semibold text-grove max-md:min-h-10 hover:text-grove-hover"
            >
              <Plus className="h-3.5 w-3.5" />
              <span>Add Item</span>
            </button>
            </div>
          </div>

          {failedLists.map((list) => (
            <p key={list.name} role="alert" className="text-xs text-ink-2">
              Could not load {list.name}.{' '}
              <button
                type="button"
                onClick={() => void list.retry()}
                className="cursor-pointer font-semibold text-grove max-md:min-h-10 hover:text-grove-hover"
              >
                Try again
              </button>
            </p>
          ))}

          {fields.map((field, idx) => {
            const itemErr = errors.items?.[idx];
            return (
              <div key={field.id} className="space-y-2 rounded-xl border border-line bg-canvas p-3">
                <div className="flex items-center gap-2">
                  <input
                    {...register(`items.${idx}.description`)}
                    placeholder="Item description"
                    aria-label={`Item ${idx + 1} description`}
                    className={cn(smallInput, 'flex-1', itemErr?.description && 'border-danger')}
                  />
                  {fields.length > 1 && (
                    <button
                      type="button"
                      onClick={() => remove(idx)}
                      aria-label={`Remove item ${idx + 1}`}
                      className="grid h-9 w-9 shrink-0 cursor-pointer place-items-center rounded-lg text-danger max-md:h-10 max-md:w-10 hover:bg-danger-wash"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  )}
                </div>
                <div className="grid grid-cols-[repeat(auto-fit,minmax(5.25rem,1fr))] gap-2 text-xs">
                  <div>
                    <label className="mb-1 block text-[11px] font-medium text-muted" title="Number of units, e.g. 10 sessions">Sessions / Qty</label>
                    <input
                      {...register(`items.${idx}.quantity`, { setValueAs: toNumberOrUndefined })}
                      type="number"
                      min={1}
                      aria-label={`Item ${idx + 1} quantity`}
                      className={cn(smallInput, itemErr?.quantity && 'border-danger')}
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] font-medium text-muted">Unit Price (₹)</label>
                    <input
                      {...register(`items.${idx}.unit_price`, { setValueAs: toNumberOrUndefined })}
                      type="number"
                      min={0}
                      step="0.01"
                      readOnly={!!items[idx]?.fixed_price}
                      title={items[idx]?.fixed_price ? 'Fixed price from the fee list' : undefined}
                      aria-label={`Item ${idx + 1} unit price`}
                      className={cn(smallInput, items[idx]?.fixed_price && 'cursor-not-allowed bg-slate-100', itemErr?.unit_price && 'border-danger')}
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] font-medium text-muted">Total</label>
                    <div className="flex h-9 items-center font-semibold tabular-nums text-ink">{rupees(lineTotal(idx))}</div>
                  </div>
                </div>
                {itemErr && (
                  <p className={errorText}>
                    {[itemErr.description, itemErr.unit_price, itemErr.quantity]
                      .flatMap((e) => (e?.message ? [`${e.message}.`] : []))
                      .join(' ')}
                  </p>
                )}
              </div>
            );
          })}
        </div>

        {/* Summary */}
        <div className="space-y-3 rounded-xl border border-line bg-canvas p-4 text-sm">
          <div className="flex items-center justify-between">
            <span className="text-muted">Subtotal</span>
            <span className="font-semibold tabular-nums text-ink">{rupees(subtotal)}</span>
          </div>
          <div className={cn('grid gap-4', SHOW_TAX ? 'grid-cols-2' : 'grid-cols-1 sm:max-w-[50%]')}>
            <div>
              <div className="mb-1 flex items-center justify-between">
                <label htmlFor={discountMode === 'percent' ? 'inv-discount-pct' : 'inv-discount'} className="text-[11px] font-medium text-muted">
                  Discount ({discountMode === 'percent' ? '%' : '₹'})
                </label>
                <ModeSwitch mode={discountMode} onChange={setDiscountMode} label="Discount" />
              </div>
              {discountMode === 'percent' ? (
                <input
                  id="inv-discount-pct"
                  value={discountPct}
                  onChange={(e) => setDiscountPct(e.target.value)}
                  type="number"
                  min={0}
                  max={100}
                  step="0.01"
                  aria-invalid={Boolean(discountError || needsPermission)}
                  aria-describedby="inv-discount-problem"
                  className={cn(smallInput, (discountError || needsPermission) && 'border-danger')}
                />
              ) : (
                <input
                  id="inv-discount"
                  {...register('discount_amount', { setValueAs: (v) => num(v) })}
                  type="number"
                  min={0}
                  step="0.01"
                  aria-describedby="inv-discount-problem"
                  className={cn(smallInput, (discountError || needsPermission || errors.discount_amount) && 'border-danger')}
                />
              )}
              {discountMode === 'percent' && !discountError && <p className="mt-1 text-[11px] tabular-nums text-muted">= {rupees(discountAmount)}</p>}
            </div>
            {/* Tax is hidden on new invoices until the founders decide on GST (D-030, R2-2).
                tax_amount stays 0; the API still accepts tax and old taxed invoices still show it. */}
            {SHOW_TAX && (
              <div>
                <div className="mb-1 flex items-center justify-between">
                  <label htmlFor={taxMode === 'percent' ? 'inv-tax-pct' : 'inv-tax'} className="text-[11px] font-medium text-muted">
                    Tax ({taxMode === 'percent' ? '%' : '₹'})
                  </label>
                  <ModeSwitch mode={taxMode} onChange={setTaxMode} label="Tax" />
                </div>
                {taxMode === 'percent' ? (
                  <input id="inv-tax-pct" value={taxPct} onChange={(e) => setTaxPct(e.target.value)} type="number" min={0} max={100} step="0.01" className={smallInput} />
                ) : (
                  <input id="inv-tax" {...register('tax_amount', { setValueAs: (v) => num(v) })} type="number" min={0} step="0.01" className={smallInput} />
                )}
                {taxMode === 'percent' && <p className="mt-1 text-[11px] tabular-nums text-muted">= {rupees(taxAmount)} (on amount after discount)</p>}
              </div>
            )}
          </div>
          <p id="inv-discount-problem" role="status" className={cn(errorText, 'empty:hidden')}>
            {discountError || (needsPermission ? DISCOUNT_NEEDS_PERMISSION : errors.discount_amount?.message)}
          </p>
          {reasonNeeded && !discountError && !needsPermission && (
            <div>
              <label htmlFor="inv-discount-reason" className="mb-1 block text-[11px] font-medium text-muted">
                Reason for discount above {DISCOUNT_REASON_THRESHOLD}% *
              </label>
              <textarea
                id="inv-discount-reason"
                value={discountReason}
                onChange={(e) => {
                  setDiscountReason(e.target.value);
                  if (discountReasonError) setDiscountReasonError('');
                }}
                rows={2}
                maxLength={500}
                placeholder="e.g. Staff family, hardship approved by owner"
                aria-invalid={Boolean(discountReasonError)}
                aria-describedby="inv-discount-reason-help"
                className={cn(
                  smallInput,
                  'h-auto resize-none py-2',
                  discountReasonError && 'border-danger focus:border-danger focus:ring-danger/15',
                )}
              />
              <p id="inv-discount-reason-help" className={discountReasonError ? errorText : 'mt-1 text-[11px] text-muted'}>
                {discountReasonError || 'Saved with the invoice in the audit log.'}
              </p>
            </div>
          )}
          <div className="flex items-center justify-between border-t border-line pt-3 font-bold">
            <span className="text-ink">Total Payable</span>
            <span className="tabular-nums text-grove">{rupees(totalAmount)}</span>
          </div>
        </div>

        <div className="flex items-center justify-end gap-3 border-t border-line pt-4">
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={createInvoice.isPending}>
            {createInvoice.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
            <span>Generate Invoice</span>
          </Button>
        </div>
      </form>
    </SlideOver>
  );
}
