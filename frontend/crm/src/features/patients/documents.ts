/** Patient documents: shared by the Documents tab and the add-patient form. */
import { useEffect, useState } from 'react';
import { API_BASE_URL } from '../../lib/api-client';
import { getStoredToken } from '../../lib/auth';
import type { PatientDocumentFormValues } from '../../lib/schemas';
import { hasCapability } from '../../config/permissions';

export type DocumentCategory = PatientDocumentFormValues['category'];

export const CATEGORIES: { value: DocumentCategory; label: string }[] = [
  { value: 'medical_report', label: 'Medical Report' },
  { value: 'prescription', label: 'Prescription' },
  { value: 'lab_result', label: 'Lab Result' },
  { value: 'x_ray_scan', label: 'X-ray / Scan' },
  { value: 'consent_form', label: 'Consent Form' },
  { value: 'id_proof', label: 'ID Proof' },
  { value: 'other', label: 'Other' },
];
export const categoryLabel = (v: string | null | undefined) => CATEGORIES.find((c) => c.value === v)?.label ?? 'Document';

/** Mirrors the backend list (app/services/document_access.py); the server decides. */
const NON_CLINICAL: readonly string[] = ['id_proof', 'consent_form'];
export const isClinicalCategory = (v: string) => !NON_CLINICAL.includes(v);

export function opensClinicalDocuments(role: string | null | undefined): boolean {
  return role !== 'front_desk' && (hasCapability('assessments.view') || hasCapability('treatments.view'));
}

export const CLINICAL_UPLOAD_NOTE = 'After saving, only a therapist or admin can open this document.';
export const MAX_DOCUMENT_BYTES = 10 * 1024 * 1024;
export const DOCUMENT_ACCEPT = 'image/*,application/pdf';

export interface FileProblemCopy {
  empty: (name: string) => string;
  tooLarge: (name: string) => string;
}

const STAFF_FILE_COPY: FileProblemCopy = {
  empty: (name) => `${name} is empty. Choose another file.`,
  tooLarge: (name) => `${name} is larger than 10 MB.`,
};

export function fileProblem(file: File, copy: FileProblemCopy = STAFF_FILE_COPY): string | null {
  if (file.size === 0) return copy.empty(file.name);
  if (file.size > MAX_DOCUMENT_BYTES) return copy.tooLarge(file.name);
  return null;
}

export function formatFileSize(bytes: number | null | undefined): string {
  if (!bytes) return 'Unknown size';
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export const nameWithoutExtension = (name: string) => name.replace(/\.[A-Za-z0-9]{1,8}$/, '').trim() || name;

const EXTENSION: Record<string, string> = { 'application/pdf': 'pdf', 'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp' };

export function downloadName(label: string, fileType: string): string {
  const ext = EXTENSION[fileType];
  return !ext || label.toLowerCase().endsWith(`.${ext}`) ? label : `${label}.${ext}`;
}

export async function fetchDocumentBlob(id: string): Promise<Blob> {
  const res = await fetch(`${API_BASE_URL}/documents/${id}/download`, {
    headers: { Authorization: `Bearer ${getStoredToken()}` },
  });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new Error(body?.detail?.message || 'Could not open this document. Try again.');
  }
  return res.blob();
}

/** A temporary address for a file held in the browser; released on change. */
export function useObjectUrl(blob: Blob | null): string | null {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!blob) {
      setUrl(null);
      return;
    }
    const next = URL.createObjectURL(blob);
    setUrl(next);
    return () => URL.revokeObjectURL(next);
  }, [blob]);
  return url;
}
