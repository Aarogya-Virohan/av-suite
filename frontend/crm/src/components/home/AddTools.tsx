'use client';

import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { Loader2 } from 'lucide-react';
import { apiClient } from '../../lib/api-client';
import { marketplaceUrl } from '../../lib/marketplace';
import { useAuthStore } from '../../store';
import { Card, CardHeader } from '../ui/brand';
import { addableProducts, type CatalogRow } from '../../features/hub/home';

function useCatalog(enabled: boolean) {
  return useQuery({
    queryKey: ['hub', 'catalog'],
    enabled,
    staleTime: 5 * 60 * 1000,
    retry: 1,
    queryFn: async (): Promise<CatalogRow[]> => {
      const res = await apiClient.get('/marketplace/products');
      return (res.data?.data ?? res.data ?? []) as CatalogRow[];
    },
  });
}

/** Keys of the tools on sale in the marketplace. Empty while loading and after an error. */
function useToolsOnSale(enabled: boolean): ReadonlySet<string> {
  const { data, isError } = useQuery({
    queryKey: ['subscriptions', 'tool-prices'],
    enabled,
    staleTime: 5 * 60 * 1000,
    retry: false,
    queryFn: async (): Promise<string[]> => {
      const res = await apiClient.get('/subscriptions/public/tool-prices');
      return ((res.data?.data ?? []) as { id: string }[]).map((t) => t.id);
    },
  });
  return new Set(enabled && !isError ? data : []);
}

/**
 * Tools the clinic could add. No price and no buying here: the clinic admin gets
 * a link to the marketplace for a tool on sale there, the rest goes through AV support.
 */
export function AddTools({ enabled }: { enabled: boolean }) {
  const { data, isPending, isError } = useCatalog(enabled);
  const items = addableProducts(data);
  const role = useAuthStore((s) => s.role);
  const marketplace = marketplaceUrl();
  const onSale = useToolsOnSale(marketplace !== null && role === 'admin' && items.length > 0);

  return (
    <section data-testid="home-add-tools" className="space-y-3">
      <h2 className="font-display text-[17px] font-bold text-ink">Add tools</h2>
      {isPending && !isError ? (
        <div className="flex h-20 items-center justify-center">
          <Loader2 className="h-5 w-5 animate-spin text-grove" />
        </div>
      ) : isError ? (
        <Card className="p-5">
          <p className="text-sm text-muted">We could not load this just now. Please try again in a moment.</p>
        </Card>
      ) : items.length === 0 ? (
        <Card className="p-5">
          <p className="text-sm text-muted">You have every tool available for your clinic.</p>
        </Card>
      ) : (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {items.map((p) => (
            <Card key={p.product_key} className="p-4" data-product={p.product_key}>
              <CardHeader title={p.name} className="mb-1" />
              {p.description && <p className="text-[13px] text-muted">{p.description}</p>}
              {onSale.has(p.product_key) ? (
                <a
                  href={`${marketplace}/#tools`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="mt-1 inline-flex min-h-10 items-center text-[13px] font-semibold text-grove hover:text-grove-hover"
                >
                  Add on the marketplace
                </a>
              ) : (
                <p className="mt-3 text-[13px] font-medium text-ink-2">Contact AV support to add this tool.</p>
              )}
            </Card>
          ))}
        </div>
      )}
    </section>
  );
}
