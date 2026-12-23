'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { Plus } from 'lucide-react';
import { RequirePermission } from '@/components/auth/RequirePermission';
import { Badge, buttonVariants, Card, PageHeader } from '@/components/ui/brand';
import { DataTable, type Column } from '@/components/ui/DataTable';
import { ErrorCard } from '@/components/ui/ErrorCard';
import { isPublished } from '@/features/marketplace/forms';
import { useNewsletterCount, usePosts } from '@/features/marketplace/hooks';
import { formatDate, formatNumber } from '@/lib/format';
import { errorMessage } from '@/lib/platform-api/errors';
import { UI_PAGE_SIZE, type ContentPost } from '@/lib/platform-api/types';
import { useCan } from '@/store/session';

export default function ArticlesPage() {
  return (
    <RequirePermission permission="platform.store.read">
      <ArticleList />
    </RequirePermission>
  );
}

/** Numbers only: the console never shows an email address of a reader. */
function NewsletterCount() {
  const { data } = useNewsletterCount();
  return (
    <Card className="flex flex-wrap items-center gap-x-8 gap-y-2 px-5 py-4 text-sm">
      <p className="font-semibold text-ink">Newsletter readers</p>
      <p className="text-muted">
        Active <span className="ml-1 font-bold tabular-nums text-ink">{data ? formatNumber(data.active) : '-'}</span>
      </p>
      <p className="text-muted">
        Total <span className="ml-1 font-bold tabular-nums text-ink">{data ? formatNumber(data.total) : '-'}</span>
      </p>
    </Card>
  );
}

function ArticleList() {
  const canEdit = useCan('platform.store.manage');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState<number>(UI_PAGE_SIZE);
  const query = usePosts({ page, page_size: pageSize });

  const columns: Column<ContentPost>[] = [
    {
      key: 'title',
      header: 'Title',
      render: (p) => (
        <div className="min-w-[220px]">
          <Link href={`/marketplace/articles/${p.id}`} className="font-semibold text-ink hover:text-grove">
            {p.title}
          </Link>
          <p className="text-xs text-muted">{p.topic}</p>
        </div>
      ),
    },
    { key: 'kind', header: 'Type', render: (p) => (p.kind === 'article' ? 'Article' : 'Newsletter') },
    {
      key: 'status',
      header: 'Status',
      render: (p) => (
        <Badge tone={isPublished(p) ? 'ok' : 'neutral'} className="whitespace-nowrap">
          {isPublished(p) ? 'Published' : 'Not published'}
        </Badge>
      ),
    },
    { key: 'published_at', header: 'First published', render: (p) => <span className="whitespace-nowrap">{formatDate(p.published_at)}</span> },
    { key: 'updated_at', header: 'Last change', render: (p) => <span className="whitespace-nowrap">{formatDate(p.updated_at)}</span> },
    {
      key: 'open',
      header: '',
      render: (p) => (
        <Link href={`/marketplace/articles/${p.id}`} aria-label={`${canEdit ? 'Edit' : 'View'} ${p.title}`} className={buttonVariants({ variant: 'secondary' })}>
          {canEdit ? 'Edit' : 'View'}
        </Link>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Articles"
        subtitle="Articles and newsletter issues on the marketplace."
        actions={
          canEdit ? (
            <Link href="/marketplace/articles/new" className={buttonVariants()}>
              <Plus className="h-4 w-4" />
              New article
            </Link>
          ) : null
        }
      />
      <NewsletterCount />
      {query.isError ? (
        <ErrorCard message={errorMessage(query.error, 'Could not load the articles.')} onRetry={() => query.refetch()} />
      ) : (
        <DataTable
          columns={columns}
          data={query.data?.data ?? []}
          isLoading={query.isLoading}
          emptyMessage="No articles yet."
          totalItems={query.data?.meta.total ?? 0}
          currentPage={page}
          pageSize={pageSize}
          onPageChange={setPage}
          onPageSizeChange={setPageSize}
        />
      )}
    </div>
  );
}
