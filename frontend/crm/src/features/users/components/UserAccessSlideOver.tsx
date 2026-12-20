'use client';

import React, { useState } from 'react';
import { toast } from 'sonner';
import { Loader2 } from 'lucide-react';
import { SlideOver } from '../../../components/ui/SlideOver';
import { Button } from '../../../components/ui/brand';
import { useAuthStore } from '../../../store';
import type { User } from '../../../types/api';
import {
  OWNER_ACCOUNT_NOTE,
  STATE_LABEL,
  type AccessChanges,
  changesToSend,
  roleLabel,
  summarise,
  useApplyStandardAccess,
  useSaveUserAccess,
  useStandardAccessPreview,
  useUserAccess,
} from '../access';
import { type ToolKey, enabledTools } from '../tools';
import { AccessFields, AccessSummary } from './AccessFields';
import { ToolCheckboxes } from './ToolCheckboxes';

const sameTools = (a: ToolKey[], b: ToolKey[]) => a.length === b.length && a.every((k) => b.includes(k));

/** One screen for what a staff member can do: access areas, additional permissions, tools. */
export function UserAccessSlideOver({ user, onClose }: { user: User | null; onClose: () => void }) {
  const { data, isLoading, error } = useUserAccess(user?.id);
  const save = useSaveUserAccess();
  const apply = useApplyStandardAccess();
  const [changes, setChanges] = useState<AccessChanges>({});
  const [tools, setTools] = useState<ToolKey[]>([]);
  const [confirming, setConfirming] = useState(false);
  const [saveError, setSaveError] = useState('');
  const preview = useStandardAccessPreview(user?.id ?? '', confirming);
  const myId = useAuthStore((s) => s.userId);
  const fetchMe = useAuthStore((s) => s.fetchMe);

  React.useEffect(() => {
    setChanges({});
    setConfirming(false);
    setSaveError('');
  }, [user?.id]);

  React.useEffect(() => {
    if (data) setTools(enabledTools(data.tools));
  }, [data]);

  if (!user) return null;
  const name = `${user.first_name} ${user.last_name}`.trim();
  const role = data?.role ?? user.role;
  const before = data ? enabledTools(data.tools) : [];
  // The clinic owner's account seen by someone else: read only (the backend refuses changes).
  const readOnly = !!data?.is_owner && user.id !== myId;
  const context = { role, tools, toolsBefore: before, toolsAvailable: data?.tools_available, readOnly };
  const toolsChanged = !!data && !sameTools(tools, before);
  const toSend = changesToSend(changes, tools);
  const dirty = toolsChanged || Object.keys(toSend).length > 0;

  const done = (message: string) => {
    toast.success(message);
    if (user.id === myId) void fetchMe();
    setChanges({});
    setConfirming(false);
  };

  const fail = (err: any) => {
    // The server owns the rules; show its reason and keep the panel open.
    const message = err?.message || 'Could not save. Try again.';
    setSaveError(message);
    toast.error(message);
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaveError('');
    try {
      await save.mutateAsync({ userId: user.id, access: toSend, ...(toolsChanged ? { tools } : {}) });
      done(`Access saved for ${name}`);
      onClose();
    } catch (err) {
      fail(err);
    }
  };

  const applyStandard = async () => {
    setSaveError('');
    try {
      await apply.mutateAsync(user.id);
      done(`Standard access applied for ${name}`);
    } catch (err) {
      fail(err);
    }
  };

  return (
    <SlideOver isOpen onClose={onClose} title="Access" subtitle={`${name} · ${roleLabel(role)}`}>
      {isLoading ? (
        <div className="flex items-center gap-2 text-sm text-muted">
          <Loader2 className="h-4 w-4 animate-spin" /> Loading access...
        </div>
      ) : error || !data ? (
        <p className="text-sm text-ink">{(error as Error | null)?.message || 'Could not load access. Reload the page.'}</p>
      ) : (
        <form onSubmit={submit} className="space-y-4" noValidate>
          {readOnly ? (
            <p data-testid="owner-read-only" className="rounded-xl border border-line bg-card p-3 text-sm font-medium text-ink">
              {OWNER_ACCOUNT_NOTE}
            </p>
          ) : (
          <div className="rounded-xl border border-line bg-card p-3">
            {!confirming ? (
              <Button type="button" variant="secondary" onClick={() => setConfirming(true)}>
                Apply standard access for {roleLabel(role)}
              </Button>
            ) : (
              <div className="space-y-2" role="group" aria-label="Confirm standard access">
                <p className="text-sm font-semibold text-ink">Standard access for {roleLabel(role)}</p>
                {preview.isLoading ? (
                  <p className="text-sm text-muted">Checking what changes...</p>
                ) : preview.error ? (
                  <p className="text-sm text-ink">{(preview.error as Error).message}</p>
                ) : preview.data?.length === 0 ? (
                  <p className="text-sm text-muted">{name} already has the standard access. Nothing changes.</p>
                ) : (
                  <ul className="space-y-1 text-sm text-ink">
                    {preview.data?.map((c) => (
                      <li key={c.label}>
                        {c.label}: {STATE_LABEL[c.before]} → <span className="font-semibold">{STATE_LABEL[c.after]}</span>
                      </li>
                    ))}
                  </ul>
                )}
                <p className="text-xs text-muted">
                  Tool access stays as it is.{dirty ? ' Changes you have not saved are cleared.' : ''}
                </p>
                <div className="flex gap-2">
                  {!!preview.data?.length && (
                    <Button type="button" onClick={applyStandard} disabled={apply.isPending}>
                      {apply.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
                      <span>Confirm changes</span>
                    </Button>
                  )}
                  <Button type="button" variant="ghost" onClick={() => setConfirming(false)}>
                    Close
                  </Button>
                </div>
              </div>
            )}
          </div>
          )}

          <AccessFields options={data} changes={changes} onChange={(c) => { setChanges(c); setSaveError(''); }} context={context} disabled={readOnly} />
          <ToolCheckboxes value={tools} onChange={(t) => { setTools(t); setSaveError(''); }} available={data.tools_available} role={role} disabled={readOnly} />
          <AccessSummary name={name} role={role} summary={summarise(data, changes, context)} />

          {saveError && (
            <div role="alert" className="rounded-xl border border-line bg-canvas p-3 text-sm font-medium text-ink">
              Not saved. {saveError}
            </div>
          )}
          <div className="flex items-center justify-end gap-3 border-t border-line pt-4">
            <Button type="button" variant="ghost" onClick={onClose}>
              {readOnly ? 'Close' : 'Cancel'}
            </Button>
            {!readOnly && (
              <Button type="submit" disabled={save.isPending || !dirty}>
                {save.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
                <span>Save access</span>
              </Button>
            )}
          </div>
        </form>
      )}
    </SlideOver>
  );
}
