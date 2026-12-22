'use client';

import React from 'react';
import { toast } from 'sonner';
import { SlideOver } from '@/components/ui/SlideOver';
import { STORE_LIMITS, type StoreBrand, type StoreCategory } from '@/lib/platform-api/types';
import { useCan } from '@/store/session';
import { CheckField, PanelForm, TextField } from './fields';
import { changedFields, groupBody, groupForm } from './forms';
import { useSaveGroup, type GroupKind } from './hooks';
import { useStoreForm } from './useForm';

const FIELDS = ['name', 'slug', 'sort_order', 'country_code'];

/** A category or a brand. `row` null = new. */
export function GroupPanel({ kind, row, onClose }: { kind: GroupKind; row: StoreCategory | StoreBrand | null; onClose: () => void }) {
  const canEdit = useCan('platform.store.manage');
  const save = useSaveGroup(kind, row?.id ?? null);
  const start = () => groupForm(row ?? undefined);
  const { form, errors, message, update, accept, showServerError } = useStoreForm(start);
  const brand = kind === 'brands';
  const word = brand ? 'brand' : 'category';

  const submit = async () => {
    const { errors: found, body } = groupBody(form, brand);
    if (!accept(found)) return;
    const changes = row ? changedFields(groupBody(start(), brand).body, body) : body;
    if (Object.keys(changes).length === 0) return onClose();
    try {
      await save.mutateAsync(changes);
      toast.success(brand ? 'Brand saved.' : 'Category saved.');
      onClose();
    } catch (error) {
      showServerError(error, FIELDS);
    }
  };

  return (
    <SlideOver isOpen onClose={save.isPending ? () => undefined : onClose} title={row?.name ?? `New ${word}`}>
      <PanelForm canEdit={canEdit} saving={save.isPending} message={message} onSubmit={submit} onClose={onClose}>
        <TextField label="Name" value={form.name} max={STORE_LIMITS.name120} error={errors.name} onChange={(v) => update('name', v)} />
        <TextField label="Slug" value={form.slug} max={120} error={errors.slug} hint="Used in the web address." onChange={(v) => update('slug', v)} />
        {brand ? (
          <TextField label="Country" value={form.country_code} max={2} error={errors.country_code} hint="Two letters, for example IN for India." onChange={(v) => update('country_code', v.toUpperCase())} />
        ) : null}
        <TextField label="Order" inputMode="numeric" value={form.sort_order} error={errors.sort_order} hint="Lower numbers come first." onChange={(v) => update('sort_order', v)} />
        <CheckField label="On" hint={`When off, the website does not show this ${word}.`} checked={form.is_active} onChange={(v) => update('is_active', v)} />
      </PanelForm>
    </SlideOver>
  );
}
