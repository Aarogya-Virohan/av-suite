'use client';

import React, { useState } from 'react';
import { useForm, useWatch } from 'react-hook-form';
import { toast } from 'sonner';
import { Loader2 } from 'lucide-react';
import { SlideOver } from '../../../components/ui/SlideOver';
import { PatientFormValues, toPatientPayload } from '../../../lib/schemas';
import { formatPersonName } from '../../../lib/person-name';
import { useCreatePatient, useUploadPatientDocument } from '../api';
import { Button } from '../../../components/ui/brand';
import { hasCapability, usePermissionSubscription } from '../../../config/permissions';
import { nameWithoutExtension } from '../documents';
import { staffPatientResolver } from '../staffPatientForm';
import { DocumentPicker, DocumentResults, type PendingDocument } from './NewPatientDocuments';
import { PatientFormFields } from './PatientFormFields';
import { PreferredLanguageField } from './PreferredLanguageField';
import { SamePhoneHint, useSamePhone } from './SamePhoneHint';

interface AddPatientSlideOverProps {
  isOpen: boolean;
  onClose: () => void;
}

const EMPTY: PatientFormValues = {
  first_name: '',
  last_name: '',
  date_of_birth: '',
  age: '',
  phone: '',
  gender: null,
  chief_complaint: '',
  referral_source: null,
  preferred_language: null,
  status: 'active',
};

export function AddPatientSlideOver({ isOpen, onClose }: AddPatientSlideOverProps) {
  usePermissionSubscription();
  const createPatient = useCreatePatient();
  const uploadDocument = useUploadPatientDocument();
  const [documents, setDocuments] = useState<PendingDocument[]>([]);
  /** Set once the patient exists; the form then only deals with the files. */
  const [saved, setSaved] = useState<{ id: string; name: string } | null>(null);
  const canUpload = hasCapability('documents.upload');
  const uploading = documents.some((d) => d.status === 'uploading') || (!!saved && documents.some((d) => d.status === 'ready'));

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
    control,
    setValue,
  } = useForm<PatientFormValues>({
    resolver: staffPatientResolver,
    defaultValues: EMPTY,
  });
  const samePhone = useSamePhone(useWatch({ control, name: 'phone' }), { enabled: isOpen && !saved });

  React.useEffect(() => {
    if (isOpen) {
      reset(EMPTY);
      setDocuments([]);
      setSaved(null);
    }
  }, [isOpen, reset]);

  const update = (id: number, patch: Partial<PendingDocument>) =>
    setDocuments((all) => all.map((d) => (d.id === id ? { ...d, ...patch } : d)));

  /** The same upload the Documents tab uses. */
  const upload = async (patientId: string, doc: PendingDocument): Promise<boolean> => {
    update(doc.id, { status: 'uploading', message: undefined });
    const payload = new FormData();
    payload.append('label', nameWithoutExtension(doc.file.name).slice(0, 200));
    payload.append('category', doc.category);
    payload.append('file', doc.file);
    try {
      await uploadDocument.mutateAsync({ patientId, payload });
      update(doc.id, { status: 'done' });
      return true;
    } catch (err: any) {
      update(doc.id, { status: 'failed', message: err?.message });
      return false;
    }
  };

  const onSubmit = async (values: PatientFormValues) => {
    // Found only now: show it first. The button then says "Save anyway".
    if (await samePhone.isNews()) return;
    let patient: { id?: string } | undefined;
    try {
      patient = await createPatient.mutateAsync(toPatientPayload(values) as PatientFormValues);
    } catch (err: any) {
      console.error(err);
      toast.error(err?.message || 'Failed to create patient');
      return;
    }
    const name = formatPersonName(null, values.first_name, values.last_name);
    toast.success(`Patient ${name} created successfully`);
    if (!documents.length || !patient?.id) {
      onClose();
      return;
    }
    setSaved({ id: patient.id, name });
    let allUploaded = true;
    // One at a time, so a slow connection shows clear progress.
    for (const doc of documents) allUploaded = (await upload(patient.id, doc)) && allUploaded;
    if (allUploaded) onClose();
  };

  const retry = async (doc: PendingDocument) => {
    if (!saved) return;
    const others = documents.filter((d) => d.id !== doc.id);
    if ((await upload(saved.id, doc)) && others.every((d) => d.status === 'done')) {
      toast.success('All documents uploaded');
      onClose();
    }
  };

  // Closing in the middle of an upload would lose sight of what was saved.
  const close = () => {
    if (!uploading) onClose();
  };

  return (
    <SlideOver
      isOpen={isOpen}
      onClose={close}
      title={saved ? 'Patient saved' : 'Add New Patient'}
      subtitle={saved ? saved.name : 'Create a new patient record'}
    >
      {saved ? (
        <div className="space-y-4">
          <DocumentResults documents={documents} onRetry={retry} />
          {documents.some((d) => d.status === 'failed') && (
            <p className="text-xs text-muted">The patient is saved. You can also add documents later from the patient&apos;s Documents tab.</p>
          )}
          <div className="flex justify-end border-t border-line pt-4">
            <Button type="button" onClick={close} disabled={uploading}>
              Done
            </Button>
          </div>
        </div>
      ) : (
        <form onSubmit={handleSubmit(onSubmit)} className="space-y-6" noValidate>
          <PatientFormFields register={register} control={control} setValue={setValue} errors={errors}
            idPrefix="add-patient"
            genderRowExtra={<PreferredLanguageField control={control} idPrefix="add-patient" />}
          />
          {canUpload && <DocumentPicker value={documents} onChange={setDocuments} />}
          <SamePhoneHint found={samePhone.found} />
          <div className="flex items-center justify-end gap-3 border-t border-line pt-4">
            <Button type="button" variant="ghost" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={createPatient.isPending || isSubmitting}>
              {(createPatient.isPending || isSubmitting) && <Loader2 className="h-4 w-4 animate-spin" />}
              <span>{samePhone.found.length ? 'Save anyway' : 'Save Patient'}</span>
            </Button>
          </div>
        </form>
      )}
    </SlideOver>
  );
}
