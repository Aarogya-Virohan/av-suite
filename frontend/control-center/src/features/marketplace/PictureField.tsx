'use client';

import React, { useId, useState } from 'react';
import { ImageIcon, Upload } from 'lucide-react';
import { buttonVariants, FieldLabel } from '@/components/ui/brand';
import { cn } from '@/lib/cn';
import { platformApi } from '@/lib/platform-api';
import { errorMessage, isPlatformApiError } from '@/lib/platform-api/errors';
import { IMAGE_TYPES } from '@/lib/platform-api/types';
import type { Picture } from './blocks';
import { FieldMessage } from './fields';
import { imageFileProblem, imageSrc } from './images';

/** The picture, or a neutral placeholder when it cannot be shown here. */
export function StoreImage({ url, alt, className }: { url: string | null | undefined; alt: string; className?: string }) {
  const src = imageSrc(url);
  const [failed, setFailed] = useState<string | null>(null);
  const box = cn('grid shrink-0 place-items-center overflow-hidden rounded-[10px] border border-line bg-slate-100 text-slate-400', className);
  if (!src || failed === src) {
    return (
      <span className={box} role="img" aria-label={alt || 'Picture'}>
        <ImageIcon className="h-5 w-5" aria-hidden="true" />
      </span>
    );
  }
  return (
    <span className={box}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={src} alt={alt} onError={() => setFailed(src)} className="h-full w-full object-contain" />
    </span>
  );
}

function uploadProblem(error: unknown): string {
  if (isPlatformApiError(error)) {
    if (error.status === 413) return 'This picture is larger than 10 MB. Choose a smaller one.';
    if (error.status === 415 || error.status === 422) return 'This picture could not be read. Choose a JPG, PNG or WebP picture.';
  }
  return errorMessage(error, 'The picture was not uploaded. Please try again.');
}

/** Choose a file, check it, send it, show the progress. The path arrives through onUploaded. */
export function UploadButton({ label, onUploaded, onBusy }: { label: string; onUploaded: (picture: Picture) => void; onBusy: (by: 1 | -1) => void }) {
  const id = useId();
  const [percent, setPercent] = useState<number | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  const send = async (file: File) => {
    const wrong = imageFileProblem(file);
    setProblem(wrong);
    if (wrong) return;
    setPercent(0);
    onBusy(1);
    try {
      onUploaded((await platformApi().uploadStoreImage(file, setPercent)).data);
    } catch (error) {
      setProblem(uploadProblem(error));
    } finally {
      setPercent(null);
      onBusy(-1);
    }
  };

  return (
    <div>
      <input
        id={id}
        type="file"
        accept={IMAGE_TYPES.join(',')}
        disabled={percent !== null}
        className="peer sr-only"
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = ''; // the same file can be chosen again
          if (file) void send(file);
        }}
      />
      <label
        htmlFor={id}
        className={cn(
          buttonVariants({ variant: 'secondary' }),
          'cursor-pointer peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-grove peer-disabled:cursor-not-allowed peer-disabled:opacity-50',
        )}
      >
        <Upload className="h-4 w-4" aria-hidden="true" />
        {label}
      </label>
      {percent !== null ? (
        <div className="mt-2">
          <div role="progressbar" aria-label="Upload" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100} className="h-1.5 overflow-hidden rounded-full bg-slate-100">
            <div className="h-full rounded-full bg-grove transition-all" style={{ width: `${percent}%` }} />
          </div>
          <p className="mt-1 text-xs text-muted">{percent < 100 ? `Uploading, ${percent}%` : 'Almost done'}</p>
        </div>
      ) : null}
      <FieldMessage error={problem ?? undefined} />
    </div>
  );
}

/** One picture: preview, upload, remove. */
export function PictureField({
  label,
  picture,
  alt = '',
  error,
  onChange,
  onBusy,
}: {
  label: string;
  picture: Picture | null;
  alt?: string;
  error?: string;
  onChange: (picture: Picture | null) => void;
  onBusy: (by: 1 | -1) => void;
}) {
  return (
    <div>
      <FieldLabel>{label}</FieldLabel>
      <div className="flex flex-wrap items-start gap-3">
        <StoreImage url={picture?.url} alt={alt} className="h-24 w-32" />
        <div className="min-w-0 space-y-2">
          <UploadButton label={picture ? 'Change picture' : 'Upload picture'} onUploaded={onChange} onBusy={onBusy} />
          {picture ? (
            <button type="button" onClick={() => onChange(null)} className="min-h-10 cursor-pointer px-1 text-xs font-semibold text-ink-2 hover:text-ink disabled:cursor-not-allowed disabled:opacity-50">
              Remove picture
            </button>
          ) : null}
        </div>
      </div>
      <FieldMessage error={error} hint="JPG, PNG or WebP, up to 10 MB." />
    </div>
  );
}
