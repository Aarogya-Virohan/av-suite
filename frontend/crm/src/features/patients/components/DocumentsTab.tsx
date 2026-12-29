'use client';

import React, { useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { toast } from 'sonner';
import { patientDocumentFormSchema, PatientDocumentFormValues } from '../../../lib/schemas';
import { SlideOver } from '../../../components/ui/SlideOver';
import { FileText, Download, Eye, Plus, Loader2, Trash2 } from 'lucide-react';
import { Button, Card, FieldLabel, inputClass } from '../../../components/ui/brand';
import { cn } from '../../../lib/cn';
import { useAuthStore } from '../../../store';

import { usePatientDocuments, useRemovePatientDocument, useUploadPatientDocument } from '../api';
import {
  CATEGORIES,
  CLINICAL_UPLOAD_NOTE,
  DOCUMENT_ACCEPT,
  categoryLabel,
  downloadName,
  fetchDocumentBlob,
  fileProblem,
  formatFileSize,
  isClinicalCategory,
  opensClinicalDocuments,
} from '../documents';
import { FilePreview } from './FilePreview';
import { LoadError } from './LoadError';
import { canPerformAction, usePermissionSubscription } from '../../../config/permissions';

const docDate = new Intl.DateTimeFormat('en-IN', { timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', year: 'numeric' });

export function DocumentsTab({ patientId }: { patientId: string }) {
  usePermissionSubscription();
  const canUpload = canPerformAction('uploadDocument');
  const { data: response, isLoading, error, refetch } = usePatientDocuments(patientId);
  const documents = response?.items || [];
  const [isSlideOpen, setIsSlideOpen] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [viewing, setViewing] = useState<{ label: string; blob: Blob } | null>(null);
  const role = useAuthStore((s) => s.role);
  const opensClinical = opensClinicalDocuments(role);
  const removeDocument = useRemovePatientDocument();

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
    watch,
  } = useForm<PatientDocumentFormValues>({
    resolver: zodResolver(patientDocumentFormSchema),
    defaultValues: {
      patient_id: patientId,
      label: '',
      category: 'medical_report',
      notes: '',
    },
  });

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) {
      setSelectedFile(null);
      return;
    }

    const problem = fileProblem(file);
    if (problem) {
      toast.error(problem);
      e.target.value = '';
      setSelectedFile(null);
      return;
    }

    setSelectedFile(file);
  };

  const uploadDocument = useUploadPatientDocument();

  const openUpload = () => {
    reset({ patient_id: patientId, label: '', category: 'medical_report', notes: '' });
    setSelectedFile(null);
    setIsSlideOpen(true);
  };

  const onSubmit = (values: PatientDocumentFormValues) => {
    if (uploadDocument.isPending) return;
    if (!selectedFile) {
      toast.error('Please select a file to upload');
      return;
    }

    const formData = new FormData();
    formData.append('label', values.label.trim());
    formData.append('category', values.category);
    if (values.notes?.trim()) formData.append('notes', values.notes.trim());
    if (values.treatment_id) formData.append('treatment_id', values.treatment_id);
    formData.append('file', selectedFile);

    uploadDocument.mutate(
      {
        patientId,
        payload: formData,
      },
      {
        onSuccess: () => {
          toast.success('Document record saved successfully.');
          reset();
          setSelectedFile(null);
          setIsSlideOpen(false);
        },
        onError: (err: any) => {
          toast.error(err?.message || 'Failed to save document.');
        },
      }
    );
  };

  const view = async (id: string, label: string) => {
    try {
      setViewing({ label, blob: await fetchDocumentBlob(id) });
    } catch (err: any) {
      toast.error(err?.message || 'Could not open this document. Try again.');
    }
  };

  const download = async (id: string, label: string, fileType: string) => {
    try {
      const url = URL.createObjectURL(await fetchDocumentBlob(id));
      const a = document.createElement('a');
      a.href = url;
      a.download = downloadName(label, fileType);
      document.body.appendChild(a);
      a.click();
      URL.revokeObjectURL(url);
      a.remove();
    } catch (err: any) {
      toast.error(err?.message || 'Could not download this document. Try again.');
    }
  };

  const remove = async (id: string, label: string) => {
    if (!window.confirm(`Remove "${label}" from this patient?`)) return;
    try {
      await removeDocument.mutateAsync({ documentId: id, patientId });
      toast.success('Document removed');
    } catch (err: any) {
      toast.error(err?.message || 'Could not remove this document. Try again.');
    }
  };

  const iconButton = 'grid h-9 w-9 shrink-0 cursor-pointer place-items-center rounded-lg text-muted transition-colors hover:bg-grove-wash hover:text-grove';
  const category = watch('category');

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between max-sm:flex-wrap max-sm:gap-3">
        <div>
          <h3 className="font-display text-base font-bold text-ink">Patient Documents</h3>
          <p className="text-xs text-muted">Medical reports, scans, prescriptions and consent forms</p>
        </div>
        {canUpload && (
          <Button onClick={openUpload} className="shrink-0 whitespace-nowrap">
            <Plus className="h-4 w-4" />
            <span>Upload Document</span>
          </Button>
        )}
      </div>

      {error && !response ? (
        <LoadError what="documents" error={error} onRetry={() => refetch()} />
      ) : (
      <Card className="overflow-hidden">
        {isLoading ? (
          <div className="flex items-center justify-center gap-2 p-8 text-sm text-muted">
            <Loader2 className="h-4 w-4 animate-spin text-grove" /> Loading documents...
          </div>
        ) : documents.length === 0 ? (
          <div className="p-8 text-center text-sm text-muted">No documents uploaded for this patient.</div>
        ) : (
          <div className="divide-y divide-line-soft">
            {documents.map((doc) => {
              const when = docDate.format(new Date(doc.created_at));
              const by = doc.uploaded_by_name ? `uploaded by ${doc.uploaded_by_name}` : null;
              const title = doc.restricted ? ['Clinical document', when, by].filter(Boolean).join(' · ') : doc.label;
              const canOpen = !doc.restricted && doc.can_open !== false;
              return (
                <div key={doc.id} data-testid="document-row" className="flex items-center justify-between gap-3 p-4 transition-colors hover:bg-canvas/70">
                  <div className="flex min-w-0 items-center gap-3">
                    <span className="grid h-10 w-10 shrink-0 place-items-center rounded-[10px] bg-logo-teal-wash text-logo-teal-ink">
                      <FileText className="h-5 w-5" />
                    </span>
                    <div className="min-w-0">
                      <p className={cn('text-sm font-semibold text-ink', doc.restricted ? 'break-words' : 'truncate')}>{title}</p>
                      {!doc.restricted && (
                        <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-muted">
                          <span className="rounded-full bg-slate-100 px-2 py-0.5 font-medium text-ink-2">{categoryLabel(doc.category)}</span>
                          <span>{formatFileSize(doc.file_size)}</span>
                          <span aria-hidden="true">·</span>
                          <span>{when}</span>
                          {by && <span>· {by}</span>}
                        </div>
                      )}
                    </div>
                  </div>

                  <div className="flex shrink-0 items-center gap-1">
                    {canOpen && (
                      <>
                        <button onClick={() => view(doc.id, doc.label)} title="View" aria-label={`View ${doc.label}`} className={iconButton}>
                          <Eye className="h-4 w-4" />
                        </button>
                        <button onClick={() => download(doc.id, doc.label, doc.file_type)} title="Download" aria-label={`Download ${doc.label}`} className={iconButton}>
                          <Download className="h-4 w-4" />
                        </button>
                      </>
                    )}
                    {doc.can_remove && (
                      <button onClick={() => remove(doc.id, title)} disabled={removeDocument.isPending} title="Remove" aria-label={`Remove ${title}`} className={iconButton}>
                        <Trash2 className="h-4 w-4" />
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Card>
      )}

      <SlideOver isOpen={!!viewing} onClose={() => setViewing(null)} title={viewing?.label ?? 'Document'}>
        {viewing && <FilePreview blob={viewing.blob} name={viewing.label} tall />}
      </SlideOver>

      {/* Upload SlideOver */}
      <SlideOver
        isOpen={isSlideOpen}
        onClose={() => setIsSlideOpen(false)}
        title="Upload Patient Document"
        subtitle="Attach MRI scans, prescriptions or lab reports"
      >
        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
          <div>
            <FieldLabel htmlFor="doc-label">Document Label *</FieldLabel>
            <input id="doc-label" {...register('label')} type="text" placeholder="e.g. Lumbar Spine MRI Report" className={cn(inputClass, errors.label && 'border-danger')} />
            {errors.label && <p className="mt-1.5 text-xs font-medium text-danger">{errors.label.message}</p>}
          </div>

          <div>
            <FieldLabel htmlFor="doc-category">Category *</FieldLabel>
            <select id="doc-category" {...register('category')} className={inputClass}>
              {CATEGORIES.map((c) => (
                <option key={c.value} value={c.value}>
                  {c.label}
                </option>
              ))}
            </select>
            {!opensClinical && isClinicalCategory(category) && <p className="mt-1.5 text-xs text-muted">{CLINICAL_UPLOAD_NOTE}</p>}
          </div>

          <div>
            <FieldLabel htmlFor="doc-file">File (PDF or image, max 10MB) *</FieldLabel>
            <input
              id="doc-file"
              type="file"
              onChange={handleFileChange}
              accept={DOCUMENT_ACCEPT}
              className="w-full cursor-pointer text-xs text-muted file:mr-4 file:cursor-pointer file:rounded-lg file:border-0 file:bg-grove-wash file:px-4 file:py-2 file:text-xs file:font-semibold file:text-grove hover:file:bg-[#d3eedc]"
            />
            {selectedFile && (
              <div className="mt-2 space-y-1.5">
                <p className="text-xs text-muted">{selectedFile.name} · {formatFileSize(selectedFile.size)}</p>
                <FilePreview blob={selectedFile} name={selectedFile.name} />
              </div>
            )}
          </div>

          <div>
            <FieldLabel htmlFor="doc-notes">Notes</FieldLabel>
            <textarea id="doc-notes" {...register('notes')} rows={2} placeholder="Additional comments..." maxLength={2000} className={cn(inputClass, 'h-auto py-2')} />
          </div>

          <div className="flex items-center justify-end gap-3 border-t border-line pt-4">
            <Button type="button" variant="ghost" onClick={() => setIsSlideOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={uploadDocument.isPending}>
              {uploadDocument.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
              <span>{uploadDocument.isPending ? 'Uploading...' : 'Upload Document'}</span>
            </Button>
          </div>
        </form>
      </SlideOver>
    </div>
  );
}
