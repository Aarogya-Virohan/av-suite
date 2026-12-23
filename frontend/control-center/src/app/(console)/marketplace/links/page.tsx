'use client';

import React, { useState } from 'react';
import { Plus } from 'lucide-react';
import { RequirePermission } from '@/components/auth/RequirePermission';
import { Badge, Button, PageHeader } from '@/components/ui/brand';
import { DataTable, type Column } from '@/components/ui/DataTable';
import { ErrorCard } from '@/components/ui/ErrorCard';
import { useSiteItems } from '@/features/marketplace/hooks';
import { SITE_ITEM_LABEL } from '@/features/marketplace/labels';
import { SiteItemPanel } from '@/features/marketplace/SiteItemPanel';
import { formatDateTime } from '@/lib/format';
import { errorMessage } from '@/lib/platform-api/errors';
import type { StoreSiteItem } from '@/lib/platform-api/types';
import { useCan } from '@/store/session';

export default function LinksPage() {
  return (
    <RequirePermission permission="platform.store.read">
      <SiteItemList />
    </RequirePermission>
  );
}

function shownWhen(item: StoreSiteItem): string {
  if (!item.starts_at && !item.ends_at) return 'All the time';
  if (!item.ends_at) return `From ${formatDateTime(item.starts_at)}`;
  if (!item.starts_at) return `Until ${formatDateTime(item.ends_at)}`;
  return `${formatDateTime(item.starts_at)} to ${formatDateTime(item.ends_at)}`;
}

function SiteItemList() {
  const canEdit = useCan('platform.store.manage');
  const query = useSiteItems();
  const [open, setOpen] = useState<StoreSiteItem | 'new' | null>(null);
  const row = open === 'new' ? null : open;

  const columns: Column<StoreSiteItem>[] = [
    {
      key: 'title',
      header: 'Title',
      render: (i) => (
        <div className="min-w-[180px] max-w-[320px]">
          <p className="font-semibold text-ink">{i.title}</p>
          <p className="truncate text-xs text-muted">{i.url ?? 'No web address'}</p>
        </div>
      ),
    },
    { key: 'kind', header: 'Type', render: (i) => <span className="whitespace-nowrap">{SITE_ITEM_LABEL[i.kind]}</span> },
    { key: 'when', header: 'Shown (IST)', render: (i) => <div className="min-w-[180px]">{shownWhen(i)}</div> },
    { key: 'is_active', header: 'Website', render: (i) => <Badge tone={i.is_active ? 'ok' : 'neutral'}>{i.is_active ? 'On' : 'Off'}</Badge> },
    { key: 'sort_order', header: 'Order', render: (i) => <span className="tabular-nums">{i.sort_order}</span> },
    {
      key: 'open',
      header: '',
      render: (i) => (
        <Button type="button" variant="secondary" aria-label={`${canEdit ? 'Edit' : 'View'} ${i.title}`} onClick={() => setOpen(i)}>
          {canEdit ? 'Edit' : 'View'}
        </Button>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Links and banners"
        subtitle="Links to our websites and offer banners on the marketplace."
        actions={
          canEdit ? (
            <Button type="button" onClick={() => setOpen('new')}>
              <Plus className="h-4 w-4" />
              New link or banner
            </Button>
          ) : null
        }
      />
      {query.isError ? (
        <ErrorCard message={errorMessage(query.error, 'Could not load the links and banners.')} onRetry={() => query.refetch()} />
      ) : (
        <DataTable columns={columns} data={query.data ?? []} isLoading={query.isLoading} emptyMessage="No links or banners yet." onRowClick={setOpen} />
      )}
      {open ? <SiteItemPanel key={row?.id ?? 'new'} row={row} onClose={() => setOpen(null)} /> : null}
    </div>
  );
}
