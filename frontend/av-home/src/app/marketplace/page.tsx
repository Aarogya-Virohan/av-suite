'use client';

import { ArrowUpRight, Check, Layers } from 'lucide-react';
import { CenterNote, Loading, Paused, Shell } from '../../components/Shell';
import { RequestAccess } from '../../components/RequestAccess';
import { ProductIcon } from '../../components/icons';
import { useHome } from '../../components/useHome';
import { toolUrl } from '../../lib/hub';
import { groupCatalog, PRICES, toolForProduct, visibleBlocks, type CatalogItem } from '../../lib/products';

export default function MarketplacePage() {
  const { state, reload } = useHome({ catalog: true });

  if (state.kind === 'loading') return <Loading text="Loading the marketplace..." />;
  if (state.kind === 'paused') return <Paused />;
  if (state.kind === 'error') {
    return (
      <CenterNote
        title="Could not load the marketplace"
        text={state.message}
        action={
          <button type="button" onClick={reload} className="btn-primary h-10 cursor-pointer rounded-full px-5 text-sm font-semibold">
            Try again
          </button>
        }
      />
    );
  }

  const { ctx, catalog = [] } = state.data;
  const clinicName = ctx.active_workspace?.name ?? null;
  const groups = groupCatalog(catalog);
  const blocks = visibleBlocks(catalog);

  return (
    <Shell clinicName={clinicName} title="Marketplace" subtitle="Every AV Suite tool in one place. Ask AV support to add a tool to your clinic.">
      {blocks.length > 0 && (
        <section aria-labelledby="blocks-title" className="mb-10">
          <h2 id="blocks-title" className="sr-only">
            Tool sets
          </h2>
          <ul className="grid grid-cols-1 gap-4 md:grid-cols-2">
            {blocks.map(({ block, products, allEnabled }) => (
              <li key={block.key} className="block-card p-5 sm:p-6" data-testid={`block-${block.key}`}>
                <div className="flex items-center gap-3">
                  <span className="grid h-11 w-11 place-items-center rounded-xl bg-white/10 text-lime shadow-[0_1px_0_rgba(255,255,255,0.2)_inset]">
                    <Layers className="h-5 w-5" />
                  </span>
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-wider text-lime">Tool set</p>
                    <h3 className="font-display text-xl font-bold">{block.title}</h3>
                  </div>
                </div>
                <p className="mt-3 text-sm text-[#c3c9e6]">{block.blurb}</p>
                <ul className="mt-4 flex flex-wrap gap-2">
                  {products.map((p) => (
                    <li key={p.product_key} className="rounded-full bg-white/10 px-3 py-1 text-xs font-medium text-white">
                      {p.name}
                    </li>
                  ))}
                </ul>
                <div className="mt-5">
                  {allEnabled ? (
                    <p className="inline-flex items-center gap-2 text-sm font-semibold text-lime">
                      <Check className="h-4 w-4" />
                      Your clinic has all of these
                    </p>
                  ) : (
                    <RequestAccess what={`the ${block.title} tool set`} clinicName={clinicName} dark />
                  )}
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      <Section id="clinical" title="Clinical tools" items={groups.clinical} clinicName={clinicName} />
      <Section id="management" title="Clinic management" items={groups.management} clinicName={clinicName} />

      {groups.clinical.length === 0 && groups.management.length === 0 && (
        <p className="raised p-6 text-center text-sm text-muted">No tools to show right now.</p>
      )}
    </Shell>
  );
}

function Section({ id, title, items, clinicName }: { id: string; title: string; items: CatalogItem[]; clinicName: string | null }) {
  if (items.length === 0) return null;
  return (
    <section aria-labelledby={`${id}-title`} className="mb-10">
      <h2 id={`${id}-title`} className="mb-4 font-display text-lg font-bold text-ink">
        {title}
      </h2>
      <ul className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {items.map((item) => (
          <li key={item.product_key}>
            <ProductCard item={item} clinicName={clinicName} />
          </li>
        ))}
      </ul>
    </section>
  );
}

function ProductCard({ item, clinicName }: { item: CatalogItem; clinicName: string | null }) {
  const tool = toolForProduct(item.product_key);
  const href = tool ? toolUrl(tool.key) : null;
  const price = PRICES[item.product_key];

  return (
    <article className="raised lift flex h-full flex-col p-5" data-testid={`product-${item.product_key}`}>
      <div className="flex items-start justify-between gap-3">
        <span className="tile grid h-12 w-12 place-items-center rounded-2xl">
          <ProductIcon productKey={item.product_key} className="h-5 w-5" />
        </span>
        {item.enabled && (
          <span className="inline-flex items-center gap-1 rounded-full bg-grove-wash px-2.5 py-1 text-xs font-semibold text-grove">
            <Check className="h-3.5 w-3.5" />
            In your clinic
          </span>
        )}
      </div>
      <h3 className="mt-4 font-display text-lg font-bold text-ink">{item.name}</h3>
      {item.description && <p className="mt-1 text-sm text-muted">{item.description}</p>}

      {/* Price and payment slot: filled when founders share prices (PRICES in lib/products.ts). */}
      {price && (
        <p className="mt-3 text-sm font-semibold text-ink" data-slot="price">
          {price.label}
          {price.period && <span className="font-normal text-muted"> / {price.period}</span>}
        </p>
      )}

      <div className="mt-auto pt-5">
        {item.enabled ? (
          href ? (
            <a href={href} className="inline-flex items-center gap-1 text-sm font-semibold text-grove">
              Open
              <ArrowUpRight className="h-4 w-4" />
            </a>
          ) : (
            <p className="text-xs font-medium text-muted">Part of your clinic plan.</p>
          )
        ) : (
          <RequestAccess what={item.name} clinicName={clinicName} />
        )}
      </div>
    </article>
  );
}
