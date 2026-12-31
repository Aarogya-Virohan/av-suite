'use client';

import React, { useState } from 'react';
import { toast } from 'sonner';
import { Loader2 } from 'lucide-react';
import { SlideOver } from '../../../components/ui/SlideOver';
import { Button, FieldLabel, inputClass } from '../../../components/ui/brand';
import { apiErrorCode } from '../../../lib/api-client';
import { cn } from '../../../lib/cn';
import type { Package } from '../../../types/api';
import { normalizePrice } from '../../settings/feeItems';
import { usePackages, useSavePackage, type PackageInput } from '../api';

const errorText = 'mt-1.5 text-xs font-medium text-danger';
const MAX_PRICE = 99999999.99;
const MAX_WHOLE = 2147483647;

interface Props {
  /** null = a new package. */
  item: Package | null;
  isOpen: boolean;
  onClose: () => void;
}

const wholeNumber = (raw: string) => (/^\d+$/.test(raw.trim()) && Number(raw) >= 1 && Number(raw) <= MAX_WHOLE ? Number(raw) : null);

/** Add or edit a package of the catalogue (LIVE-C2), in the style of the Fee List. */
export function PackageSlideOver({ item, isOpen, onClose }: Props) {
  const save = useSavePackage();
  const { refetch } = usePackages(false);
  // The version the form was filled from: what changed is measured against it.
  const [base, setBase] = useState<Package | null>(null);
  const [name, setName] = useState('');
  const [sessions, setSessions] = useState('');
  const [price, setPrice] = useState('');
  const [validity, setValidity] = useState('');
  const [active, setActive] = useState(true);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [changedElsewhere, setChangedElsewhere] = useState('');

  const fill = (pkg: Package | null) => {
    setBase(pkg);
    setName(pkg?.name ?? '');
    setSessions(pkg ? String(pkg.total_sessions) : '');
    setPrice(pkg ? String(Number(pkg.price)) : '');
    setValidity(pkg ? String(pkg.validity_days) : '');
    setActive(pkg ? pkg.status === 'active' : true);
    setErrors({});
    setChangedElsewhere('');
  };

  React.useEffect(() => {
    if (isOpen) fill(item);
  }, [isOpen, item]);

  const reload = async () => {
    // A failed refetch still hands back the list from before: that is not the new version.
    const { data, isError } = await refetch();
    const fresh = isError ? undefined : data?.find((p) => p.id === base?.id);
    if (fresh) fill(fresh);
    else toast.error('Could not load the package. Please try again.');
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (save.isPending) return;
    const next: Record<string, string> = {};
    const total = wholeNumber(sessions);
    const days = wholeNumber(validity);
    const normalized = normalizePrice(price);
    if (!name.trim()) next.name = 'Enter a name for the package';
    if (total == null) next.sessions = 'Enter a whole number, e.g. 10';
    if (days == null) next.validity = 'Enter the number of days, e.g. 60';
    if (normalized == null) next.price = 'Enter a price, e.g. 5000 or 4999.50';
    else if (Number(normalized) > MAX_PRICE) next.price = 'This price is too large';
    setErrors(next);
    if (Object.keys(next).length) return;

    const values: PackageInput = {
      name: name.trim(),
      total_sessions: total as number,
      price: normalized as string,
      validity_days: days as number,
    };
    try {
      if (!base) {
        await save.mutateAsync({ values });
        toast.success('Package added');
      } else {
        const changes: Partial<PackageInput> = {};
        if (values.name !== base.name) changes.name = values.name;
        if (values.total_sessions !== base.total_sessions) changes.total_sessions = values.total_sessions;
        if (Number(values.price) !== Number(base.price)) changes.price = values.price;
        if (values.validity_days !== base.validity_days) changes.validity_days = values.validity_days;
        if (active !== (base.status === 'active')) changes.status = active ? 'active' : 'inactive';
        if (Object.keys(changes).length) {
          await save.mutateAsync({ id: base.id, values: { ...changes, expected_updated_at: base.updated_at } });
          toast.success('Package updated');
        }
      }
      onClose();
    } catch (err: any) {
      if (apiErrorCode(err) === 'CHANGED_ELSEWHERE') setChangedElsewhere(err.message);
      else toast.error(err?.message || 'Could not save the package');
    }
  };

  const field = (
    id: string,
    label: string,
    value: string,
    set: (v: string) => void,
    error: string | undefined,
    props: React.InputHTMLAttributes<HTMLInputElement>,
  ) => (
    <div>
      <FieldLabel htmlFor={id}>{label}</FieldLabel>
      <input
        id={id}
        value={value}
        onChange={(e) => set(e.target.value)}
        aria-invalid={Boolean(error)}
        className={cn(inputClass, error && 'border-danger')}
        {...props}
      />
      {error && <p className={errorText}>{error}</p>}
    </div>
  );

  return (
    <SlideOver
      isOpen={isOpen}
      onClose={onClose}
      title={item ? 'Edit Package' : 'Add Package'}
      subtitle={item ? 'Invoices that are already made stay as they are' : 'Shown as a ready line on Create Invoice'}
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
        {field('pkg-name', 'Name *', name, setName, errors.name, { maxLength: 255, placeholder: 'e.g. Back pain care, 10 sessions' })}
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          {field('pkg-sessions', 'Sessions *', sessions, setSessions, errors.sessions, { inputMode: 'numeric', placeholder: '10' })}
          {field('pkg-price', 'Price (₹) *', price, setPrice, errors.price, { inputMode: 'decimal', placeholder: '5000' })}
          {field('pkg-validity', 'Valid for (days) *', validity, setValidity, errors.validity, { inputMode: 'numeric', placeholder: '60' })}
        </div>
        {base && (
          <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-line bg-canvas p-3">
            <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} className="mt-0.5 h-4 w-4 accent-grove" />
            <span className="text-sm">
              <span className="font-semibold text-ink">Offer this package on new invoices</span>
              <span className="block text-xs text-muted">Untick it when the clinic no longer sells this package. It stays in this list.</span>
            </span>
          </label>
        )}
        <div className="flex items-center justify-end gap-3 border-t border-line pt-4">
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={save.isPending}>
            {save.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
            <span>{item ? 'Save Changes' : 'Add Package'}</span>
          </Button>
        </div>
      </form>
    </SlideOver>
  );
}
