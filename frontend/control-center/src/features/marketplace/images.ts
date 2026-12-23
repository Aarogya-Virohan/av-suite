import { IMAGE_MAX_BYTES, IMAGE_TYPES } from '@/lib/platform-api/types';

/** Base address of the marketplace website, or null when it is not set. */
export function marketplaceBase(value: string | undefined = process.env.NEXT_PUBLIC_MARKETPLACE_URL): string | null {
  const text = (value ?? '').trim();
  return /^https?:\/\/[^\s/]+/i.test(text) ? text.replace(/\/+$/, '') : null;
}

/** Address to show, or null for the neutral placeholder. "/store/..." pictures live on the marketplace website. */
export function imageSrc(url: string | null | undefined, base: string | null = marketplaceBase()): string | null {
  if (!url) return null;
  if (url.startsWith('/store/')) return base ? `${base}${url}` : null;
  return /^(https?:\/\/|blob:)/i.test(url) ? url : null;
}

/** Checked before anything is sent. Null = fine. */
export function imageFileProblem(file: { type: string; size: number }): string | null {
  if (!(IMAGE_TYPES as readonly string[]).includes(file.type)) return 'Choose a JPG, PNG or WebP picture.';
  if (file.size === 0) return 'This file is empty. Choose another picture.';
  if (file.size > IMAGE_MAX_BYTES) return 'This picture is larger than 10 MB. Choose a smaller one.';
  return null;
}
