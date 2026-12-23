'use client';

import React from 'react';
import { toast } from 'sonner';
import { SlideOver } from '@/components/ui/SlideOver';
import { STORE_LIMITS, TOOL_STATES, type StoreTool, type ToolState } from '@/lib/platform-api/types';
import { useCan } from '@/store/session';
import { CheckField, PairRows, PanelForm, SelectField, TextField } from './fields';
import { canGoLive, changedFields, toolBody, toolForm } from './forms';
import { useSaveTool } from './hooks';
import { TOOL_STATE_LABEL } from './labels';
import { PictureField } from './PictureField';
import { useStoreForm } from './useForm';

const FIELDS = ['name', 'verb', 'summary', 'outcomes', 'image_path', 'state', 'sort_order', 'seo_title', 'seo_description'];

export function ToolPanel({ tool, onClose }: { tool: StoreTool; onClose: () => void }) {
  const canEdit = useCan('platform.store.manage');
  const save = useSaveTool(tool.id);
  const { form, errors, message, busy, update, accept, showServerError, onBusy } = useStoreForm(() => toolForm(tool));
  const live = canGoLive(tool);

  const submit = async () => {
    const { errors: found, body } = toolBody(form);
    if (!accept(found)) return;
    const changes = changedFields(toolBody(toolForm(tool)).body, body);
    if (Object.keys(changes).length === 0) return onClose();
    try {
      await save.mutateAsync(changes);
      toast.success('Tool saved.');
      onClose();
    } catch (error) {
      showServerError(error, FIELDS);
    }
  };

  return (
    <SlideOver isOpen onClose={save.isPending ? () => undefined : onClose} title={tool.name} subtitle="How this tool looks on the marketplace">
      <PanelForm canEdit={canEdit} busy={busy} saving={save.isPending} message={message} onSubmit={submit} onClose={onClose}>
        <SelectField
          label="State"
          value={form.state}
          error={errors.state}
          hint={live ? undefined : 'Live is not available yet: this tool is not linked to an AV Suite product.'}
          onChange={(v) => update('state', v as ToolState)}
        >
          {TOOL_STATES.map((s) => (
            <option key={s} value={s} disabled={s === 'live' && !live}>
              {TOOL_STATE_LABEL[s]}
            </option>
          ))}
        </SelectField>
        <TextField label="Name" value={form.name} max={STORE_LIMITS.name} error={errors.name} onChange={(v) => update('name', v)} />
        <TextField label="Short action word" value={form.verb} max={60} error={errors.verb} hint="For example: Prescribe" onChange={(v) => update('verb', v)} />
        <TextField label="Summary" rows={3} value={form.summary} max={STORE_LIMITS.text} error={errors.summary} onChange={(v) => update('summary', v)} />
        <PairRows
          title="Outcomes"
          addLabel="Add outcome"
          name="outcomes"
          firstLabel="Outcome"
          secondLabel="Text"
          firstMax={STORE_LIMITS.name}
          max={STORE_LIMITS.list}
          rows={form.outcomes}
          errors={errors}
          onChange={(change) => update('outcomes', change)}
        />
        <PictureField label="Picture" picture={form.picture} alt={tool.name} error={errors.image_path} onBusy={onBusy} onChange={(p) => update('picture', p, 'image_path')} />
        <CheckField label="Dark picture" hint="Turn on when the picture has a dark background." checked={form.is_dark} onChange={(v) => update('is_dark', v)} />
        <TextField label="Order" inputMode="numeric" value={form.sort_order} error={errors.sort_order} hint="Lower numbers come first." onChange={(v) => update('sort_order', v)} />
        <TextField label="Title for search engines" value={form.seo_title} max={255} error={errors.seo_title} onChange={(v) => update('seo_title', v)} />
        <TextField label="Description for search engines" rows={2} value={form.seo_description} max={STORE_LIMITS.text} error={errors.seo_description} onChange={(v) => update('seo_description', v)} />
      </PanelForm>
    </SlideOver>
  );
}
