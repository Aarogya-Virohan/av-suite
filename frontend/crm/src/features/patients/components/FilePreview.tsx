'use client';

import React from 'react';
import { useObjectUrl } from '../documents';

/** Shows an image or PDF held in the browser, before saving or when viewing. */
export function FilePreview({ blob, name, tall }: { blob: Blob; name: string; tall?: boolean }) {
  const url = useObjectUrl(blob);
  if (!url) return null;
  const height = tall ? 'h-[60vh]' : 'h-48';
  const isImage = blob.type.startsWith('image/');
  const isPdf = blob.type === 'application/pdf';
  return (
    <div className="space-y-1.5">
      {isImage ? (
        // eslint-disable-next-line @next/next/no-img-element -- a local object URL
        <img src={url} alt={`Preview of ${name}`} className={`${height} w-full rounded-lg border border-line bg-canvas object-contain`} />
      ) : isPdf ? (
        <iframe src={url} title={`Preview of ${name}`} className={`${height} w-full rounded-lg border border-line bg-canvas`} />
      ) : (
        <p className="rounded-lg border border-line bg-canvas p-3 text-xs text-muted">No preview for this type of file.</p>
      )}
      {(isImage || isPdf) && (
        <a href={url} target="_blank" rel="noreferrer" className="inline-block text-xs font-semibold text-grove hover:underline">
          Open preview in a new tab
        </a>
      )}
    </div>
  );
}
