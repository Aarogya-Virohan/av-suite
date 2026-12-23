'use client';

import React, { useId, useState } from 'react';
import { Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { DateField } from '@/components/forms/DateField';
import { Button, FieldLabel, inputClass } from '@/components/ui/brand';
import { SlideOver } from '@/components/ui/SlideOver';
import { cn } from '@/lib/cn';
import { SITE_ITEM_KINDS, STORE_LIMITS, type SiteItemKind, type StoreSiteItem } from '@/lib/platform-api/types';
import { useCan } from '@/store/session';
import { ConfirmDialog } from './ConfirmDialog';
import { CheckField, FieldMessage, PanelForm, SelectField, TextField } from './fields';
import { changedFields, siteItemBody, siteItemForm } from './forms';
import { useDeleteSiteItem, useSaveSiteItem } from './hooks';
import type { IstParts } from './ist';
import { SITE_ITEM_LABEL } from './labels';
import { useStoreForm } from './useForm';

const FIELDS = ['kind', 'title', 'text', 'url', 'button_label', 'starts_at', 'ends_at', 'sort_order'];

function WhenField({ label, value, fallback, error, onChange }: { label: string; value: IstParts; fallback: string; error?: string; onChange: (value: IstParts) => void }) {
  const id = useId();
  return (
    <div>
      <FieldLabel htmlFor={id}>{label}</FieldLabel>
      <div className="flex gap-2">
        <DateField id={id} value={value.day} invalid={!!error} className="min-w-0 flex-1" onChange={(day) => onChange({ day, time: day ? value.time || fallback : '' })} />
        <input type="time" aria-label={`${label}, time`} value={value.time} disabled={!value.day} onChange={(e) => onChange({ ...value, time: e.target.value })} className={cn(inputClass, 'w-[124px] shrink-0')} />
      </div>
      <FieldMessage error={error} />
    </div>
  );
}

/** `row` null = new. */
export function SiteItemPanel({ row, onClose }: { row: StoreSiteItem | null; onClose: () => void }) {
  const canEdit = useCan('platform.store.manage');
  const save = useSaveSiteItem(row?.id ?? null);
  const remove = useDeleteSiteItem(row?.id ?? '');
  const [confirming, setConfirming] = useState(false);
  const start = () => siteItemForm(row ?? undefined);
  const { form, errors, message, update, accept, showServerError } = useStoreForm(start);
  const pending = save.isPending || remove.isPending;

  const submit = async () => {
    const { errors: found, body } = siteItemBody(form);
    if (!accept(found)) return;
    const changes = row ? changedFields(siteItemBody(start()).body, body) : body;
    if (Object.keys(changes).length === 0) return onClose();
    try {
      await save.mutateAsync(changes);
      toast.success('Saved.');
      onClose();
    } catch (error) {
      showServerError(error, FIELDS);
    }
  };

  const confirmDelete = async () => {
    try {
      await remove.mutateAsync(undefined);
      toast.success('Deleted.');
      onClose();
    } catch (error) {
      setConfirming(false);
      showServerError(error, []);
    }
  };

  return (
    <SlideOver isOpen onClose={pending || confirming ? () => undefined : onClose} title={row?.title ?? 'New link or banner'}>
      <PanelForm
        canEdit={canEdit}
        saving={pending}
        message={message}
        onSubmit={submit}
        onClose={onClose}
        extra={
          row ? (
            <Button type="button" variant="ghost" onClick={() => setConfirming(true)} disabled={pending}>
              <Trash2 className="h-4 w-4" />
              Delete
            </Button>
          ) : null
        }
      >
        <CheckField label="On" hint="When off, the website does not show it." checked={form.is_active} onChange={(v) => update('is_active', v)} />
        <SelectField label="Type" value={form.kind} error={errors.kind} onChange={(v) => update('kind', v as SiteItemKind)}>
          {SITE_ITEM_KINDS.map((k) => (
            <option key={k} value={k}>
              {SITE_ITEM_LABEL[k]}
            </option>
          ))}
        </SelectField>
        <TextField label="Title" value={form.title} max={STORE_LIMITS.name} error={errors.title} onChange={(v) => update('title', v)} />
        <TextField label="Text" rows={3} value={form.text} max={STORE_LIMITS.text} error={errors.text} onChange={(v) => update('text', v)} />
        <TextField label="Web address" inputMode="url" value={form.url} max={STORE_LIMITS.url} error={errors.url} hint="Starts with http:// or https://" onChange={(v) => update('url', v)} />
        <TextField label="Button text" value={form.button_label} max={60} error={errors.button_label} onChange={(v) => update('button_label', v)} />
        <WhenField label="Shows from" value={form.starts} fallback="00:00" error={errors.starts_at} onChange={(v) => update('starts', v, 'starts_at')} />
        <WhenField label="Shows until" value={form.ends} fallback="23:59" error={errors.ends_at} onChange={(v) => update('ends', v, 'ends_at')} />
        <p className="text-xs text-muted">Times are Indian time (IST). Leave the dates empty to show it all the time.</p>
        <TextField label="Order" inputMode="numeric" value={form.sort_order} error={errors.sort_order} hint="Lower numbers come first." onChange={(v) => update('sort_order', v)} />
      </PanelForm>
      {confirming && row ? (
        <ConfirmDialog
          title={`Delete “${row.title}”?`}
          text="It is removed from the website and from this list. To hide it for a while, turn it off instead."
          confirmLabel="Delete"
          cancelLabel="Keep"
          pending={remove.isPending}
          onConfirm={confirmDelete}
          onCancel={() => setConfirming(false)}
        />
      ) : null}
    </SlideOver>
  );
}
