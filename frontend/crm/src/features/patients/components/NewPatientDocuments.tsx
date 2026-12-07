'use client';

import React, { useRef } from 'react';
import { toast } from 'sonner';
import { CheckCircle2, Loader2, Paperclip, RotateCcw, Trash2 } from 'lucide-react';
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
} from '../documents';
import { FilePreview } from './FilePreview';

export interface PendingDocument {
  id: number;
  file: File;
  category: DocumentCategory;
  status: 'ready' | 'uploading' | 'done' | 'failed';
  message?: string;
}

/** The optional Documents section of the add-patient form: pick, preview, then save. */
export function DocumentPicker({ value, onChange }: { value: PendingDocument[]; onChange: (next: PendingDocument[]) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const nextId = useRef(1);
  const opensClinical = opensClinicalDocuments(useAuthStore((s) => s.role));

  const add = (files: FileList | null) => {
    const picked: PendingDocument[] = [];
    for (const file of Array.from(files ?? [])) {
      const problem = fileProblem(file);
      if (problem) toast.error(problem);
      else picked.push({ id: nextId.current++, file, category: 'medical_report', status: 'ready' });
    }
    if (picked.length) onChange([...value, ...picked]);
    if (input.current) input.current.value = '';
  };

  return (
    <section aria-labelledby="new-patient-documents" className="space-y-3 border-t border-line pt-4">
      <div>
        <h3 id="new-patient-documents" className="text-[13px] font-semibold text-ink-2">
          Documents (optional)
        </h3>
        <p className="text-xs text-muted">PDF or image, up to 10 MB each. Check the preview before saving.</p>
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
              aria-label={`Take out ${doc.file.name}`}
              title="Take out"
              className="cursor-pointer rounded-lg p-1.5 text-muted hover:bg-grove-wash hover:text-grove"
            >
              <Trash2 className="h-4 w-4" />
            </button>
          </div>
          <select
            aria-label={`Category for ${doc.file.name}`}
            value={doc.category}
            onChange={(e) => onChange(value.map((d) => (d.id === doc.id ? { ...d, category: e.target.value as DocumentCategory } : d)))}
            className={inputClass}
          >
            {CATEGORIES.map((c) => (
              <option key={c.value} value={c.value}>
                {c.label}
              </option>
            ))}
          </select>
          {!opensClinical && isClinicalCategory(doc.category) && <p className="text-xs text-muted">{CLINICAL_UPLOAD_NOTE}</p>}
          <FilePreview blob={doc.file} name={doc.file.name} />
        </div>
      ))}
      <input
        ref={input}
        type="file"
        multiple
        accept={DOCUMENT_ACCEPT}
        aria-label="Add documents"
        onChange={(e) => add(e.target.files)}
        className="w-full cursor-pointer text-xs text-muted file:mr-4 file:cursor-pointer file:rounded-lg file:border-0 file:bg-grove-wash file:px-4 file:py-2 file:text-xs file:font-semibold file:text-grove"
      />
    </section>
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
