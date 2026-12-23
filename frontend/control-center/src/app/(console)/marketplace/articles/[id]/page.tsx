'use client';

import React from 'react';
import { useParams } from 'next/navigation';
import { Loader2 } from 'lucide-react';
import { RequirePermission } from '@/components/auth/RequirePermission';
import { ErrorCard } from '@/components/ui/ErrorCard';
import { ArticleEditor } from '@/features/marketplace/ArticleEditor';
import { usePost } from '@/features/marketplace/hooks';
import { errorMessage } from '@/lib/platform-api/errors';

/** /marketplace/articles/new and /marketplace/articles/<id>. */
export default function ArticlePage() {
  const { id } = useParams<{ id: string }>();
  return id === 'new' ? (
    <RequirePermission permission="platform.store.manage">
      <ArticleEditor key="new" post={null} />
    </RequirePermission>
  ) : (
    <RequirePermission permission="platform.store.read">
      <ExistingArticle key={id} id={id} />
    </RequirePermission>
  );
}

function ExistingArticle({ id }: { id: string }) {
  const query = usePost(id);
  // The editor starts from a fresh answer, never from an older cached one.
  if (query.data && query.isFetchedAfterMount && !query.isRefetchError) return <ArticleEditor post={query.data} />;
  if (query.isError) return <ErrorCard message={errorMessage(query.error, 'Could not load this article.')} onRetry={() => query.refetch()} />;
  return (
    <div className="flex justify-center py-16 text-muted" role="status" aria-label="Loading">
      <Loader2 className="h-6 w-6 animate-spin text-grove" />
    </div>
  );
}
