'use client';

import React, { useRef } from 'react';
import { toast } from 'sonner';
import { CheckCircle2, Loader2, Paperclip, Plus, RotateCcw, Trash2 } from 'lucide-react';
import { Button, inputClass } from '../../../components/ui/brand';
import { useAuthStore } from '../../../store';
import {
  CATEGORIES,
  CLINICAL_UPLOAD_NOTE,
  DOCUMENT_ACCEPT,
  type DocumentCategory,
  categoryLabel,
  fileProblem,
  formatFileSize,
  isClinicalCategory,
  opensClinicalDocuments,
  useObjectUrl,
  type FileProblemCopy,
} from '../documents';
import { FilePreview } from './FilePreview';

export interface PendingDocument {
  id: number;
  file: File;
  category: DocumentCategory;
  status: 'ready' | 'uploading' | 'done' | 'failed';
  message?: string;
}

export interface DocumentPickerCopy extends FileProblemCopy {
  title: string;
  help: string;
  add: string;
  addAnother: string;
  takeOut: string;
  takeOutLabel: (name: string) => string;
  categoryFor: (name: string) => string;
  tooMany: (max: number) => string;
  unsupported: (name: string) => string;
}

const STAFF_PICKER_COPY: DocumentPickerCopy = {
  title: 'Documents (optional)',
  help: 'PDF or image, up to 10 MB each. Check the preview before saving.',
  add: 'Add documents',
  addAnother: 'Add another document',
  takeOut: 'Take out',
  takeOutLabel: (name) => `Take out ${name}`,
  categoryFor: (name) => `Category for ${name}`,
  tooMany: (max) => `You can add up to ${max} files.`,
  unsupported: (name) => `${name} is not a photo or PDF.`,
  empty: (name) => `${name} is empty. Choose another file.`,
  tooLarge: (name) => `${name} is larger than 10 MB.`,
};

/**
 * The optional Documents section: pick, preview, then save. Used by Add Patient
 * and by the public patient form, which passes its own words, a shorter list of
 * categories and a file limit.
 */
export function DocumentPicker({
  value,
  onChange,
  categories = CATEGORIES,
  maxFiles,
  copy = STAFF_PICKER_COPY,
  forPatient = false,
}: {
  value: PendingDocument[];
  onChange: (next: PendingDocument[]) => void;
  categories?: { value: DocumentCategory; label: string }[];
  maxFiles?: number;
  copy?: DocumentPickerCopy;
  /** The patient's own files: no staff access note, and photo previews only. */
  forPatient?: boolean;
}) {
  const input = useRef<HTMLInputElement>(null);
  const nextId = useRef(1);
  const opensClinical = opensClinicalDocuments(useAuthStore((s) => s.role));
  const full = maxFiles !== undefined && value.length >= maxFiles;

  const add = (files: FileList | null) => {
    const picked: PendingDocument[] = [];
    for (const file of Array.from(files ?? [])) {
      let problem = fileProblem(file, copy);
      if (!problem && forPatient && file.type && !/^(image\/(?!svg)|application\/pdf$)/.test(file.type)) {
        problem = copy.unsupported(file.name);
      }
      if (problem) {
        toast.error(problem);
        continue;
      }
      if (maxFiles !== undefined && value.length + picked.length >= maxFiles) {
        toast.error(copy.tooMany(maxFiles));
        break;
      }
      picked.push({ id: nextId.current++, file, category: categories[0].value, status: 'ready' });
    }
    if (picked.length) onChange([...value, ...picked]);
    if (input.current) input.current.value = '';
  };

  return (
    <section aria-labelledby="new-patient-documents" className="space-y-3 border-t border-line pt-4">
      <div>
        <h3 id="new-patient-documents" className="text-[13px] font-semibold text-ink-2">
          {copy.title}
        </h3>
        <p className="text-xs text-muted">{copy.help}</p>
      </div>
      {value.map((doc) => (
        <div key={doc.id} className="space-y-2 rounded-xl border border-line bg-canvas p-3">
          <div className="flex items-start justify-between gap-2">
            <p className="min-w-0 break-words text-xs font-semibold text-ink">
              {doc.file.name} · {formatFileSize(doc.file.size)}
            </p>
            <button
              type="button"
              onClick={() => onChange(value.filter((d) => d.id !== doc.id))}
              aria-label={copy.takeOutLabel(doc.file.name)}
              title={copy.takeOut}
              className="cursor-pointer rounded-lg p-1.5 text-muted hover:bg-grove-wash hover:text-grove"
            >
              <Trash2 className="h-4 w-4" />
            </button>
          </div>
          <select
            aria-label={copy.categoryFor(doc.file.name)}
            value={doc.category}
            onChange={(e) => onChange(value.map((d) => (d.id === doc.id ? { ...d, category: e.target.value as DocumentCategory } : d)))}
            className={inputClass}
          >
            {categories.map((c) => (
              <option key={c.value} value={c.value}>
                {c.label}
              </option>
            ))}
          </select>
          {!forPatient && !opensClinical && isClinicalCategory(doc.category) && <p className="text-xs text-muted">{CLINICAL_UPLOAD_NOTE}</p>}
          {forPatient ? <PhotoThumb file={doc.file} /> : <FilePreview blob={doc.file} name={doc.file.name} />}
        </div>
      ))}
      {/* A real button opens the picker, so a phone can add one file at a time
          without hunting for the small native control. */}
      <input
        ref={input}
        type="file"
        multiple
        accept={DOCUMENT_ACCEPT}
        aria-label={copy.add}
        aria-hidden="true"
        tabIndex={-1}
        onChange={(e) => add(e.target.files)}
        disabled={full}
        className="sr-only"
      />
      <Button type="button" variant="secondary" disabled={full} onClick={() => input.current?.click()} className="w-full sm:w-auto">
        <Plus className="h-4 w-4" />
        <span>{value.length ? copy.addAnother : copy.add}</span>
      </Button>
      {full && <p className="text-xs text-muted">{copy.tooMany(maxFiles as number)}</p>}
    </section>
  );
}

/** A small look at a chosen photo. Other files show their name only. */
function PhotoThumb({ file }: { file: File }) {
  const isPhoto = file.type.startsWith('image/');
  const url = useObjectUrl(isPhoto ? file : null);
  const [broken, setBroken] = React.useState(false);
  if (!url || broken) return null;
  return (
    // eslint-disable-next-line @next/next/no-img-element -- a local object URL
    <img src={url} alt="" onError={() => setBroken(true)} className="h-32 w-full rounded-lg border border-line bg-card object-contain" />
  );
}

/** After the patient is saved: what uploaded, and Retry for what did not. */
export function DocumentResults({ documents, onRetry }: { documents: PendingDocument[]; onRetry: (doc: PendingDocument) => void }) {
  return (
    <ul className="space-y-2">
      {documents.map((doc) => (
        <li key={doc.id} className="flex items-center justify-between gap-3 rounded-xl border border-line bg-canvas p-3">
          <div className="flex min-w-0 items-start gap-2">
            <Paperclip className="mt-0.5 h-4 w-4 shrink-0 text-muted" />
            <div className="min-w-0">
              <p className="break-words text-sm font-semibold text-ink">{doc.file.name}</p>
              <p className="text-xs text-muted">
                {categoryLabel(doc.category)}
                {doc.status === 'failed' && ` · Not uploaded. ${doc.message ?? ''}`}
                {doc.status === 'uploading' && ' · Uploading...'}
                {doc.status === 'ready' && ' · Waiting'}
                {doc.status === 'done' && ' · Uploaded'}
              </p>
            </div>
          </div>
          {doc.status === 'failed' ? (
            <Button type="button" variant="secondary" onClick={() => onRetry(doc)}>
              <RotateCcw className="h-4 w-4" />
              <span>Retry</span>
            </Button>
          ) : doc.status === 'done' ? (
            <CheckCircle2 className="h-4 w-4 shrink-0 text-ok" />
          ) : (
            <Loader2 className="h-4 w-4 shrink-0 animate-spin text-muted" />
          )}
        </li>
      ))}
    </ul>
  );
}
