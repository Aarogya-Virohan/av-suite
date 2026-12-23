'use client';

import React, { useState } from 'react';
import { Building2, Package, Plus, Tags } from 'lucide-react';
import { RequirePermission } from '@/components/auth/RequirePermission';
import { Badge, Button, PageHeader, SegmentGroup, SegmentTab } from '@/components/ui/brand';
import { DataTable, type Column } from '@/components/ui/DataTable';
import { ErrorCard } from '@/components/ui/ErrorCard';
import { GroupPanel } from '@/features/marketplace/GroupPanel';
import { useBrands, useCategories, useStoreProducts } from '@/features/marketplace/hooks';
import { countryName, STOCK_LABEL } from '@/features/marketplace/labels';
import { formatPaise } from '@/features/marketplace/money';
import { StoreImage } from '@/features/marketplace/PictureField';
import { ProductPanel } from '@/features/marketplace/ProductPanel';
import { errorMessage } from '@/lib/platform-api/errors';
import { UI_PAGE_SIZE, type StoreBrand, type StoreCategory, type StoreProduct } from '@/lib/platform-api/types';
import { useCan } from '@/store/session';

type Tab = 'products' | 'categories' | 'brands';
const NEW_LABEL: Record<Tab, string> = { products: 'New product', categories: 'New category', brands: 'New brand' };

export default function EquipmentPage() {
  return (
    <RequirePermission permission="platform.store.read">
      <Equipment />
    </RequirePermission>
  );
}

function OnOff({ on }: { on: boolean }) {
  return <Badge tone={on ? 'ok' : 'neutral'}>{on ? 'On' : 'Off'}</Badge>;
}

function Equipment() {
  const canEdit = useCan('platform.store.manage');
  const [tab, setTab] = useState<Tab>('products');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState<number>(UI_PAGE_SIZE);
  const products = useStoreProducts({ page, page_size: pageSize });
  const categories = useCategories();
  const brands = useBrands();
  /** The open row, or 'new'. */
  const [open, setOpen] = useState<StoreProduct | StoreCategory | StoreBrand | 'new' | null>(null);
  const row = open === 'new' ? null : open;
  const close = () => setOpen(null);

  const nameOf = (rows: { id: string; name: string }[] | undefined, id: string | null) => rows?.find((r) => r.id === id)?.name ?? '-';
  const action = <T extends StoreProduct | StoreCategory | StoreBrand>(): Column<T> => ({
    key: 'open',
    header: '',
    render: (r) => (
      <Button type="button" variant="secondary" aria-label={`${canEdit ? 'Edit' : 'View'} ${r.name}`} onClick={() => setOpen(r)}>
        {canEdit ? 'Edit' : 'View'}
      </Button>
    ),
  });

  const productColumns: Column<StoreProduct>[] = [
    {
      key: 'name',
      header: 'Product',
      render: (p) => (
        <div className="flex min-w-[220px] items-center gap-3">
          <StoreImage url={p.images[0]?.url} alt="" className="h-11 w-11" />
          <div className="min-w-0">
            <p className="font-semibold text-ink">{p.name}</p>
            <p className="text-xs text-muted">{nameOf(brands.data, p.brand_id)}</p>
          </div>
        </div>
      ),
    },
    { key: 'category', header: 'Category', render: (p) => nameOf(categories.data, p.category_id) },
    {
      key: 'price',
      header: 'Price with GST',
      render: (p) => <span className="whitespace-nowrap tabular-nums">{p.total_paise === null ? 'Price at launch' : formatPaise(p.total_paise)}</span>,
    },
    { key: 'stock', header: 'Stock', render: (p) => <span className="whitespace-nowrap">{STOCK_LABEL[p.stock_state]}</span> },
    { key: 'published', header: 'Website', render: (p) => <Badge tone={p.is_published ? 'ok' : 'neutral'} className="whitespace-nowrap">{p.is_published ? 'Published' : 'Not published'}</Badge> },
    action<StoreProduct>(),
  ];
  const groupColumns: Column<StoreCategory>[] = [
    { key: 'name', header: 'Name', render: (c) => <span className="font-semibold text-ink">{c.name}</span> },
    { key: 'slug', header: 'Slug' },
    { key: 'sort_order', header: 'Order', render: (c) => <span className="tabular-nums">{c.sort_order}</span> },
    { key: 'is_active', header: 'Website', render: (c) => <OnOff on={c.is_active} /> },
  ];
  const brandColumns: Column<StoreBrand>[] = [
    groupColumns[0] as Column<StoreBrand>,
    { key: 'country_code', header: 'Country', render: (b) => countryName(b.country_code) },
    ...(groupColumns.slice(1) as Column<StoreBrand>[]),
    action<StoreBrand>(),
  ];

  const active = { products, categories, brands }[tab];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Equipment"
        subtitle="Products, categories and brands on the marketplace."
        actions={
          canEdit ? (
            <Button type="button" onClick={() => setOpen('new')} disabled={tab === 'products' && !categories.data}>
              <Plus className="h-4 w-4" />
              {NEW_LABEL[tab]}
            </Button>
          ) : null
        }
      />
      <SegmentGroup>
        <SegmentTab icon={Package} active={tab === 'products'} onClick={() => setTab('products')}>
          Products
        </SegmentTab>
        <SegmentTab icon={Tags} active={tab === 'categories'} onClick={() => setTab('categories')}>
          Categories
        </SegmentTab>
        <SegmentTab icon={Building2} active={tab === 'brands'} onClick={() => setTab('brands')}>
          Brands
        </SegmentTab>
      </SegmentGroup>

      {active.isError ? (
        <ErrorCard message={errorMessage(active.error, 'Could not load this list.')} onRetry={() => active.refetch()} />
      ) : tab === 'products' ? (
        <DataTable
          columns={productColumns}
          data={products.data?.data ?? []}
          isLoading={products.isLoading}
          emptyMessage="No products yet."
          onRowClick={setOpen}
          totalItems={products.data?.meta.total ?? 0}
          currentPage={page}
          pageSize={pageSize}
          onPageChange={setPage}
          onPageSizeChange={setPageSize}
        />
      ) : tab === 'categories' ? (
        <DataTable key="categories" columns={[...groupColumns, action<StoreCategory>()]} data={categories.data ?? []} isLoading={categories.isLoading} emptyMessage="No categories yet." onRowClick={setOpen} />
      ) : (
        <DataTable key="brands" columns={brandColumns} data={brands.data ?? []} isLoading={brands.isLoading} emptyMessage="No brands yet." onRowClick={setOpen} />
      )}

      {open && tab === 'products' ? (
        <ProductPanel key={row?.id ?? 'new'} product={row as StoreProduct | null} categories={categories.data ?? []} brands={brands.data ?? []} onClose={close} />
      ) : null}
      {open && tab !== 'products' ? <GroupPanel key={row?.id ?? 'new'} kind={tab} row={row as StoreCategory | null} onClose={close} /> : null}
    </div>
  );
}
