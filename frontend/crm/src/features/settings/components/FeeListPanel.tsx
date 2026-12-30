'use client';

import React, { useState } from 'react';
import { toast } from 'sonner';
import { Loader2, Pencil, Plus, Trash2 } from 'lucide-react';
import { DataTable, Column } from '../../../components/ui/DataTable';
import { SlideOver } from '../../../components/ui/SlideOver';
import { Badge, Button, FieldLabel, inputClass } from '../../../components/ui/brand';
import { formatMoney } from '../../../lib/money';
import { cn } from '../../../lib/cn';
import { apiErrorCode } from '../../../lib/api-client';
import { LoadError, loadFailed } from '../../billing/components/LoadError';
import {
  FEE_CATEGORIES,
  type FeeCategory,
  type FeeItem,
  type FeeItemChanges,
  type FeeItemInput,
  feeCategoryLabel,
  normalizePrice,
  useFeeItems,
  useRemoveFeeItem,
  useSaveFeeItem,
} from '../feeItems';

const errorText = 'mt-1.5 text-xs font-medium text-danger';

/**
 * Settings > Fee List (CRM-2). The clinic's standard charges; Create Invoice
 * offers them as ready lines. Writes are admin only on the server.
 */
export function FeeListPanel({ canEdit }: { canEdit: boolean }) {
  const query = useFeeItems();
  const { data: items = [], isLoading } = query;
  const remove = useRemoveFeeItem();
  const [editing, setEditing] = useState<FeeItem | 'new' | null>(null);

  const columns: Column<FeeItem>[] = [
    { key: 'name', header: 'Fee item', render: (f) => <span className="font-semibold text-ink">{f.name}</span> },
    { key: 'category', header: 'Category', render: (f) => <Badge tone="neutral">{feeCategoryLabel(f.category)}</Badge> },
    {
      key: 'default_price',
      header: 'Default price',
      render: (f) => <span className="whitespace-nowrap font-semibold tabular-nums text-ink">{formatMoney(f.default_price)}</span>,
    },
    {
      key: 'price_editable',
      header: 'Price on invoice',
      render: (f) => (f.price_editable ? <span className="text-xs text-muted">Can change</span> : <Badge tone="info">Fixed</Badge>),
    },
  ];
  if (canEdit) {
    columns.push({
      key: 'actions',
      header: 'Actions',
      render: (f) => (
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setEditing(f)}
            aria-label={`Edit ${f.name}`}
            className="grid h-8 w-8 max-md:h-10 max-md:w-10 cursor-pointer place-items-center rounded-lg text-ink-2 hover:bg-canvas"
          >
            <Pencil className="h-4 w-4" />
          </button>
          <button
            type="button"
            disabled={remove.isPending}
            onClick={async () => {
              if (!window.confirm(`Remove "${f.name}" from the fee list? Old invoices keep their lines.`)) return;
              try {
                await remove.mutateAsync(f.id);
                toast.success(`${f.name} removed`);
              } catch (err: any) {
                toast.error(err?.message || 'Could not remove the fee item');
              }
            }}
            aria-label={`Remove ${f.name}`}
            className="grid h-8 w-8 max-md:h-10 max-md:w-10 cursor-pointer place-items-center rounded-lg text-danger hover:bg-danger-wash disabled:opacity-50"
          >
            <Trash2 className="h-4 w-4" />
          </button>
        </div>
      ),
    });
  }

  const nextSort = items.reduce((m, f) => Math.max(m, f.sort_order), 0) + 1;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-xl text-sm text-muted">
          Standard charges of your clinic. They show up under &quot;Add fee item&quot; when you create an invoice.
        </p>
        {canEdit && query.data && (
          <Button onClick={() => setEditing('new')}>
            <Plus className="h-4 w-4" />
            <span>Add Fee Item</span>
          </Button>
        )}
      </div>
      {loadFailed(query) ? (
        <LoadError things="the fee list" onRetry={query.refetch} />
      ) : (
      <DataTable
        columns={columns}
        data={items}
        isLoading={isLoading}
        searchField={(f) => `${f.name} ${feeCategoryLabel(f.category)}`}
        searchPlaceholder="Search fee items..."
        emptyMessage="No fee items yet. Add your consultation and session charges."
      />
      )}
      <FeeItemSlideOver
        item={editing === 'new' ? null : editing}
        isOpen={editing !== null}
        nextSort={nextSort}
        onClose={() => setEditing(null)}
      />
    </div>
  );
}

function FeeItemSlideOver({
  item,
  isOpen,
  nextSort,
  onClose,
}: {
  item: FeeItem | null;
  isOpen: boolean;
  nextSort: number;
  onClose: () => void;
}) {
  const save = useSaveFeeItem();
  const { refetch } = useFeeItems(false);
  // The version the form was filled from: what changed is measured against it.
  const [base, setBase] = useState<FeeItem | null>(null);
  const [name, setName] = useState('');
  const [category, setCategory] = useState<FeeCategory>('consultation');
  const [price, setPrice] = useState('');
  const [editable, setEditable] = useState(true);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [changedElsewhere, setChangedElsewhere] = useState('');
  // The second click of a double click comes before isPending: it would be told
  // that "someone else" changed the fee.
  const saving = React.useRef(false);

  const fill = (fee: FeeItem | null) => {
    setBase(fee);
    setName(fee?.name ?? '');
    setCategory(fee?.category ?? 'consultation');
    setPrice(fee ? String(Number(fee.default_price)) : '');
    setEditable(fee?.price_editable ?? true);
    setErrors({});
    setChangedElsewhere('');
  };

  React.useEffect(() => {
    if (isOpen) fill(item);
  }, [isOpen, item]);

  const reload = async () => {
    const { data, isError } = await refetch();
    const fresh = isError ? undefined : data?.find((f) => f.id === base?.id);
    if (fresh) fill(fresh);
    else if (isError) toast.error('Could not load the fee item. Please try again.');
    else toast.error('This fee item is no longer in the list. It may have been removed.');
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (saving.current) return;
    const next: Record<string, string> = {};
    if (!name.trim()) next.name = 'Name is required';
    const normalized = normalizePrice(price);
    if (normalized == null) next.price = 'Enter a price, e.g. 800 or 799.50';
    setErrors(next);
    if (Object.keys(next).length) return;
    const values: FeeItemInput = { name: name.trim(), category, default_price: normalized as string, price_editable: editable };
    saving.current = true;
    try {
      if (!base) {
        await save.mutateAsync({ values: { ...values, sort_order: nextSort } });
        toast.success('Fee item added');
      } else {
        const changes: FeeItemChanges = {};
        if (values.name !== base.name) changes.name = values.name;
        if (values.category !== base.category) changes.category = values.category;
        if (Number(values.default_price) !== Number(base.default_price)) changes.default_price = values.default_price;
        if (values.price_editable !== base.price_editable) changes.price_editable = values.price_editable;
        if (Object.keys(changes).length) {
          await save.mutateAsync({ id: base.id, values: { ...changes, expected_updated_at: base.updated_at } });
          toast.success('Fee item updated');
        }
      }
      onClose();
    } catch (err: any) {
      if (apiErrorCode(err) === 'CHANGED_ELSEWHERE') setChangedElsewhere(err.message);
      else toast.error(err?.message || 'Could not save the fee item');
    } finally {
      saving.current = false;
    }
  };

  return (
    <SlideOver
      isOpen={isOpen}
      onClose={onClose}
      title={item ? 'Edit Fee Item' : 'Add Fee Item'}
      subtitle="Shown as a ready line on Create Invoice"
    >
      <form onSubmit={submit} className="space-y-4" noValidate>
        {changedElsewhere && (
          <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-warn-wash p-3 text-sm text-ink">
            <p className="min-w-0 flex-1 basis-48">{changedElsewhere}</p>
            <Button type="button" variant="secondary" onClick={() => void reload()}>
              Reload
            </Button>
          </div>
        )}
        <div>
          <FieldLabel htmlFor="fee-name">Name *</FieldLabel>
          <input
            id="fee-name"
            value={name}
            maxLength={255}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Physiotherapy session"
            className={cn(inputClass, errors.name && 'border-danger')}
          />
          {errors.name && <p className={errorText}>{errors.name}</p>}
        </div>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <FieldLabel htmlFor="fee-category">Category *</FieldLabel>
            <select id="fee-category" value={category} onChange={(e) => setCategory(e.target.value as FeeCategory)} className={inputClass}>
              {FEE_CATEGORIES.map((c) => (
                <option key={c.value} value={c.value}>
                  {c.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <FieldLabel htmlFor="fee-price">Default price (₹) *</FieldLabel>
            <input
              id="fee-price"
              inputMode="decimal"
              value={price}
              onChange={(e) => setPrice(e.target.value)}
              placeholder="800"
              className={cn(inputClass, errors.price && 'border-danger')}
            />
            {errors.price && <p className={errorText}>{errors.price}</p>}
          </div>
        </div>
        <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-line bg-canvas p-3">
          <input type="checkbox" checked={editable} onChange={(e) => setEditable(e.target.checked)} className="mt-0.5 h-4 w-4 accent-grove" />
          <span className="text-sm">
            <span className="font-semibold text-ink">Staff can change the price on an invoice</span>
            <span className="block text-xs text-muted">Untick to keep this price fixed when it is added to an invoice.</span>
          </span>
        </label>
        <div className="flex items-center justify-end gap-3 border-t border-line pt-4">
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={save.isPending}>
            {save.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
            <span>{item ? 'Save Changes' : 'Add Fee Item'}</span>
          </Button>
        </div>
      </form>
    </SlideOver>
  );
}
