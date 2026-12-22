'use client';

import React, { useState } from 'react';
import { RequirePermission } from '@/components/auth/RequirePermission';
import { Badge, Button, PageHeader } from '@/components/ui/brand';
import { DataTable, type Column } from '@/components/ui/DataTable';
import { ErrorCard } from '@/components/ui/ErrorCard';
import { productLabel, useProductCatalog } from '@/features/catalog/hooks';
import { useStoreTools } from '@/features/marketplace/hooks';
import { TOOL_GROUP_LABEL, TOOL_STATE_LABEL, TOOL_STATE_TONE } from '@/features/marketplace/labels';
import { StoreImage } from '@/features/marketplace/PictureField';
import { ToolPanel } from '@/features/marketplace/ToolPanel';
import { errorMessage } from '@/lib/platform-api/errors';
import type { StoreTool } from '@/lib/platform-api/types';
import { useCan } from '@/store/session';

export default function MarketplaceToolsPage() {
  return (
    <RequirePermission permission="platform.store.read">
      <ToolList />
    </RequirePermission>
  );
}

function ToolList() {
  const canEdit = useCan('platform.store.manage');
  const query = useStoreTools();
  const { byKey } = useProductCatalog();
  const [open, setOpen] = useState<StoreTool | null>(null);

  const columns: Column<StoreTool>[] = [
    {
      key: 'name',
      header: 'Tool',
      render: (t) => (
        <div className="flex min-w-[200px] items-center gap-3">
          <StoreImage url={t.image_url} alt="" className="h-11 w-14" />
          <span className="font-semibold text-ink">{t.name}</span>
        </div>
      ),
    },
    { key: 'state', header: 'State', render: (t) => <Badge tone={TOOL_STATE_TONE[t.state]} className="whitespace-nowrap">{TOOL_STATE_LABEL[t.state]}</Badge> },
    { key: 'tool_group', header: 'Group', render: (t) => TOOL_GROUP_LABEL[t.tool_group] },
    { key: 'product_key', header: 'AV Suite product', render: (t) => (t.product_key ? productLabel(byKey, t.product_key) : <span className="text-muted">Not linked</span>) },
    { key: 'sort_order', header: 'Order', render: (t) => <span className="tabular-nums">{t.sort_order}</span> },
    {
      key: 'open',
      header: '',
      render: (t) => (
        <Button type="button" variant="secondary" aria-label={`${canEdit ? 'Edit' : 'View'} ${t.name}`} onClick={() => setOpen(t)}>
          {canEdit ? 'Edit' : 'View'}
        </Button>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader title="Tools" subtitle="The AV Suite tools as visitors see them on the marketplace." />
      {query.isError ? (
        <ErrorCard message={errorMessage(query.error, 'Could not load the tools.')} onRetry={() => query.refetch()} />
      ) : (
        <DataTable columns={columns} data={query.data ?? []} isLoading={query.isLoading} emptyMessage="No tools yet." onRowClick={setOpen} />
      )}
      {open ? <ToolPanel key={open.id} tool={open} onClose={() => setOpen(null)} /> : null}
    </div>
  );
}
