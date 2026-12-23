'use client';

import React from 'react';
import { Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { SlideOver } from '@/components/ui/SlideOver';
import { STOCK_STATES, STORE_LIMITS, type StockState, type StoreBrand, type StoreCategory, type StoreProduct } from '@/lib/platform-api/types';
import { useCan } from '@/store/session';
import { newKey, removeItem } from './blocks';
import { CheckField, FieldMessage, iconButtonClass, PairRows, PanelForm, SelectField, TextField } from './fields';
import { changedProduct, productBody, productForm } from './forms';
import { useSaveProduct } from './hooks';
import { STOCK_LABEL } from './labels';
import { formatPaise, priceValues } from './money';
import { StoreImage, UploadButton } from './PictureField';
import { useStoreForm } from './useForm';

const FIELDS = ['name', 'slug', 'category_id', 'brand_id', 'summary', 'description', 'price_paise', 'gst_rate', 'hsn_code', 'images', 'specs', 'stock_state', 'sort_order', 'seo_title', 'seo_description'];

function PriceTotal({ price, gst }: { price: string; gst: string }) {
  const result = priceValues(price, gst);
  const text = !price.trim() ? 'Price at launch' : result.ok && result.values.total_paise !== null ? formatPaise(result.values.total_paise) : '-';
  return (
    <div className="flex items-center justify-between rounded-[10px] bg-grove-wash px-4 py-3 text-sm" aria-live="polite">
      <span className="text-ink-2">Buyer pays, with GST</span>
      <span className="font-display font-bold tabular-nums text-ink">{text}</span>
    </div>
  );
}

/** `product` null = new. */
export function ProductPanel({
  product,
  categories,
  brands,
  onClose,
}: {
  product: StoreProduct | null;
  categories: StoreCategory[];
  brands: StoreBrand[];
  onClose: () => void;
}) {
  const canEdit = useCan('platform.store.manage');
  const save = useSaveProduct(product?.id ?? null);
  const start = () => productForm(product ?? undefined);
  const { form, errors, message, busy, update, accept, showServerError, onBusy } = useStoreForm(start);

  const submit = async () => {
    const { errors: found, body } = productBody(form);
    if (!accept(found)) return;
    const changes = product ? changedProduct(productBody(start()).body, body) : body;
    if (Object.keys(changes).length === 0) return onClose();
    try {
      await save.mutateAsync(changes);
      toast.success('Product saved.');
      onClose();
    } catch (error) {
      showServerError(error, FIELDS);
    }
  };

  return (
    <SlideOver isOpen onClose={save.isPending ? () => undefined : onClose} title={product?.name ?? 'New product'}>
      <PanelForm canEdit={canEdit} busy={busy} saving={save.isPending} message={message} onSubmit={submit} onClose={onClose}>
        <CheckField label="Published" hint="When off, the website does not show this product." checked={form.is_published} onChange={(v) => update('is_published', v)} />
        <TextField label="Name" value={form.name} max={STORE_LIMITS.name} error={errors.name} onChange={(v) => update('name', v)} />
        <TextField label="Slug" value={form.slug} max={160} error={errors.slug} hint="Used in the web address." onChange={(v) => update('slug', v)} />
        <div className="grid gap-5 sm:grid-cols-2">
          <SelectField label="Category" value={form.category_id} error={errors.category_id} onChange={(v) => update('category_id', v)}>
            <option value="">Choose a category</option>
            {categories.map((c) => (
              <option key={c.id} value={c.id}>
                {c.is_active ? c.name : `${c.name} (off)`}
              </option>
            ))}
          </SelectField>
          <SelectField label="Brand" value={form.brand_id} error={errors.brand_id} onChange={(v) => update('brand_id', v)}>
            <option value="">No brand</option>
            {brands.map((b) => (
              <option key={b.id} value={b.id}>
                {b.is_active ? b.name : `${b.name} (off)`}
              </option>
            ))}
          </SelectField>
          <TextField
            label="Price before GST (₹)"
            inputMode="decimal"
            value={form.price}
            error={errors.price_paise}
            hint="Leave empty for “Price at launch”."
            onChange={(v) => update('price', v, 'price_paise')}
          />
          <TextField label="GST %" inputMode="decimal" value={form.gst} error={errors.gst_rate} onChange={(v) => update('gst', v, 'gst_rate')} />
        </div>
        <PriceTotal price={form.price} gst={form.gst} />
        <div className="grid gap-5 sm:grid-cols-2">
          <SelectField label="Stock" value={form.stock_state} error={errors.stock_state} onChange={(v) => update('stock_state', v as StockState)}>
            {STOCK_STATES.map((s) => (
              <option key={s} value={s}>
                {STOCK_LABEL[s]}
              </option>
            ))}
          </SelectField>
          <TextField label="HSN code" value={form.hsn_code} max={8} error={errors.hsn_code} onChange={(v) => update('hsn_code', v)} />
        </div>
        <TextField label="Summary" rows={2} value={form.summary} max={STORE_LIMITS.text} error={errors.summary} onChange={(v) => update('summary', v)} />
        <TextField label="Description" rows={5} value={form.description} max={STORE_LIMITS.text} error={errors.description} onChange={(v) => update('description', v)} />

        <fieldset className="min-w-0 space-y-3">
          <legend className="mb-2 text-sm font-bold text-ink">Pictures</legend>
          {form.images.map((image, i) => (
            <div key={image.key} className="rounded-xl border border-line bg-canvas/60 p-3">
              <div className="flex items-start gap-3">
                <StoreImage url={image.url} alt={image.alt} className="h-16 w-16" />
                <div className="min-w-0 flex-1">
                  <TextField
                    label={`Picture ${i + 1} description`}
                    value={image.alt}
                    max={255}
                    onChange={(alt) => update('images', (all) => all.map((x) => (x.key === image.key ? { ...x, alt } : x)))}
                  />
                </div>
                <button type="button" className={`${iconButtonClass} mt-[22px]`} aria-label={`Remove picture ${i + 1}`} onClick={() => update('images', (all) => removeItem(all, image.key))}>
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
              <FieldMessage error={errors[`images.${i}`]} />
            </div>
          ))}
          {form.images.length < STORE_LIMITS.list ? (
            <UploadButton label="Add picture" onBusy={onBusy} onUploaded={(p) => update('images', (all) => [...all, { ...p, key: newKey(), alt: '' }])} />
          ) : null}
          <FieldMessage error={errors.images} hint="JPG, PNG or WebP, up to 10 MB each. The first picture is the main one." />
        </fieldset>

        <PairRows
          title="Details"
          addLabel="Add detail"
          name="specs"
          firstLabel="Detail"
          secondLabel="Value"
          firstMax={STORE_LIMITS.name120}
          max={STORE_LIMITS.list}
          rows={form.specs}
          errors={errors}
          onChange={(change) => update('specs', change)}
        />
        <TextField label="Order" inputMode="numeric" value={form.sort_order} error={errors.sort_order} hint="Lower numbers come first." onChange={(v) => update('sort_order', v)} />
        <TextField label="Title for search engines" value={form.seo_title} max={255} error={errors.seo_title} onChange={(v) => update('seo_title', v)} />
        <TextField label="Description for search engines" rows={2} value={form.seo_description} max={STORE_LIMITS.text} error={errors.seo_description} onChange={(v) => update('seo_description', v)} />
      </PanelForm>
    </SlideOver>
  );
}
