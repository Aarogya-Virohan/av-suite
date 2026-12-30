'use client';

import React, { useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { Download, Eye, FileLock2, FileText, Loader2 } from 'lucide-react';
import { SlideOver } from '../../../components/ui/SlideOver';
import { Button, FieldLabel, inputClass } from '../../../components/ui/brand';
import { apiClient } from '../../../lib/api-client';
import { displayPhone } from '../../../lib/phone';
import { staffLanguageName, useStaffLanguageNames } from '../../../lib/i18n';
import { clinicToday, localDateTimeInputToISO } from '../../../lib/datetime';
import { canPerformAction, hasCapability } from '../../../config/permissions';
import { categoryLabel, downloadName, formatFileSize } from '../../patients/documents';
import { FilePreview } from '../../patients/components/FilePreview';
import { ageDobBody, ageDobError, ageFieldFor, currentAge, MAX_AGE } from '../../patients/ageDob';
import { useAssignableTherapists } from '../api';
import { AskBeforeSaving, visitQuestion, type VisitQuestion } from '../visitCheck';
import {
  CHOOSE_PATIENT,
  NEW_PATIENT,
  fetchFormDocument,
  fetchRequest,
  readableDate,
  requestKind,
  timeToInput,
  STATUS_LABEL,
  type FormDocument,
  type FormRequest,
  type FormRequestDetail,
} from '../requests';

const sectionTitle = 'border-b border-line pb-1.5 text-xs font-bold uppercase tracking-wider text-grove';
/** The server books a request for this long (BookingService.approve_request). */
const REQUEST_VISIT_MINUTES = 30;
const GENDER: Record<string, string> = { male: 'Male', female: 'Female', other: 'Other' };

export function RequestReviewSlideOver({
  request,
  onClose,
  onChanged,
}: {
  request: FormRequest | null;
  onClose: () => void;
  onChanged: () => void;
}) {
  return (
    <SlideOver isOpen={!!request} onClose={onClose} title="Patient form" subtitle={request ? requestKind(request) : undefined}>
      {request && <Review key={request.id} requestId={request.id} onClose={onClose} onChanged={onChanged} />}
    </SlideOver>
  );
}

function Review({ requestId, onClose, onChanged }: { requestId: string; onClose: () => void; onChanged: () => void }) {
  useStaffLanguageNames();
  const queryClient = useQueryClient();
  const [detail, setDetail] = useState<FormRequestDetail | null>(null);
  const [failed, setFailed] = useState(false);
  // Nobody is preselected: staff say who this is every time.
  const [choice, setChoice] = useState<string | null>(null);
  const [age, setAge] = useState('');
  const [dob, setDob] = useState('');
  const [therapist, setTherapist] = useState('');
  const [date, setDate] = useState('');
  const [time, setTime] = useState('09:00');
  const [problem, setProblem] = useState<string | null>(null);
  const [saving, setSaving] = useState<'book' | 'add' | 'decline' | null>(null);
  // What to ask before booking, for exactly this therapist, date and time.
  const [question, setQuestion] = useState<(VisitQuestion & { key: string }) | null>(null);
  const visitKey = `${therapist}|${date}|${time}`;
  const asked = question?.key === visitKey ? question : null;
  // Closing the panel while the check runs must not book the visit.
  const open = useRef(true);
  useEffect(() => {
    open.current = true;
    return () => {
      open.current = false;
    };
  }, []);
  const [confirmDecline, setConfirmDecline] = useState(false);
  const canAct = hasCapability('booking.approve');
  const { data: therapists = [] } = useAssignableTherapists(canAct && canPerformAction('createAppointment'));

  useEffect(() => {
    let cancelled = false;
    fetchRequest(requestId)
      .then((data) => {
        if (cancelled) return;
        setDetail(data);
        const today = clinicToday();
        setDate(data.preferred_date && data.preferred_date >= today ? data.preferred_date : today);
        setTime(timeToInput(data.preferred_time));
      })
      .catch(() => !cancelled && setFailed(true));
    return () => {
      cancelled = true;
    };
  }, [requestId]);

  if (failed) return <p className="text-sm text-muted">Could not open this form. Close this panel and try again.</p>;
  if (!detail) {
    return (
      <p className="flex items-center gap-2 text-sm text-muted">
        <Loader2 className="h-4 w-4 animate-spin" /> Loading…
      </p>
    );
  }

  const pending = detail.status === 'pending';
  const hasAge = (detail.age != null && detail.age <= MAX_AGE) || !!detail.date_of_birth;
  const needsAge = choice === NEW_PATIENT && !hasAge;

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ['appointments'] });
    queryClient.invalidateQueries({ queryKey: ['patients'] });
    onChanged();
  };

  const accept = async (book: boolean, confirmed = false) => {
    if (!choice) return setProblem(CHOOSE_PATIENT);
    if (needsAge) {
      const message = ageDobError(age, dob);
      if (message) return setProblem(message);
    }
    if (book && !therapist) return setProblem('Select a therapist to book the visit.');
    if (book && (!date || !time)) return setProblem('Choose the date and time of the visit.');
    setProblem(null);
    setSaving(book ? 'book' : 'add');
    if (book && !confirmed) {
      const found = await visitQuestion({
        therapistId: therapist,
        startISO: localDateTimeInputToISO(`${date}T${time.slice(0, 5)}`),
        minutes: REQUEST_VISIT_MINUTES,
      });
      if (!open.current) return;
      if (found) {
        setQuestion({ key: visitKey, ...found });
        setSaving(null);
        return;
      }
    }
    try {
      await apiClient.post(`/appointment-requests/${detail.id}/approve`, {
        ...(choice === NEW_PATIENT ? { create_new: true } : { patient_id: choice }),
        book_appointment: book,
        ...(book ? { therapist_id: therapist, scheduled_date: date, start_time: time } : {}),
        ...(needsAge ? ageDobBody(age, dob) : {}),
      });
      toast.success(book ? `Visit booked for ${detail.name}` : `${detail.name}: saved to the patient record`);
      refresh();
      onClose();
    } catch (err: any) {
      setProblem(err?.message || 'Could not save. Please try again.');
    } finally {
      setSaving(null);
    }
  };

  const decline = async () => {
    setSaving('decline');
    setProblem(null);
    try {
      await apiClient.post(`/appointment-requests/${detail.id}/reject`);
      toast.success('Form declined');
      refresh();
      onClose();
    } catch (err: any) {
      setProblem(err?.message || 'Could not save. Please try again.');
    } finally {
      setSaving(null);
    }
  };

  const language = staffLanguageName(detail.preferred_language);
  const rows: [string, React.ReactNode][] = [
    ['Name', detail.name],
    ['Phone', displayPhone(detail.phone)],
    ['Age', currentAge(detail.age, detail.date_of_birth)],
    ['Date of birth', detail.date_of_birth ? readableDate(detail.date_of_birth) : null],
    ['Gender', detail.gender ? (GENDER[detail.gender] ?? detail.gender) : null],
    ['Chief complaint', detail.chief_complaint],
    ['Referral source', detail.referral_source],
    ['Language', language],
    ['Visit', requestKind(detail)],
    ['Notes', detail.notes],
    ['Consent', detail.consent_at ? 'Agreed on the form' : null],
  ];

  return (
    <div className="space-y-6">
      <section className="space-y-2">
        <h3 className={sectionTitle}>Details</h3>
        <dl className="space-y-1.5 text-sm">
          {rows
            .filter(([, value]) => value !== null && value !== undefined && value !== '')
            .map(([label, value]) => (
              <div key={label} className="grid grid-cols-[130px_minmax(0,1fr)] gap-3">
                <dt className="text-xs font-semibold text-muted">{label}</dt>
                <dd className="break-words text-ink">{value}</dd>
              </div>
            ))}
        </dl>
      </section>

      <section className="space-y-2">
        <h3 className={sectionTitle}>Documents</h3>
        {detail.documents.length === 0 ? (
          <p className="text-xs text-muted">{pending ? 'No documents were added.' : 'No documents are waiting on this form.'}</p>
        ) : (
          <ul className="space-y-2">
            {detail.documents.map((doc) => (
              <DocumentRow key={doc.id} requestId={detail.id} doc={doc} />
            ))}
          </ul>
        )}
      </section>

      {!pending && <p className="text-sm font-semibold text-ink-2">This form is marked {STATUS_LABEL[detail.status]}.</p>}

      {pending && canAct && (
        <>
          <fieldset className="space-y-2">
            <legend className={`${sectionTitle} w-full`}>Which patient is this?</legend>
            <p className="text-xs text-muted">
              {detail.matches.length
                ? `Patients with the number ${displayPhone(detail.phone)}. A family may share one number.`
                : `No patient has the number ${displayPhone(detail.phone)}.`}
            </p>
            {detail.matches.map((match) => (
              <PatientChoice key={match.id} checked={choice === match.id} onSelect={() => setChoice(match.id)}>
                <span className="font-semibold text-ink">{match.name}</span>
                <span className="text-xs text-muted">
                  {match.age != null ? `Age ${match.age}` : 'Age not recorded'} · {match.patient_number}
                </span>
              </PatientChoice>
            ))}
            <PatientChoice checked={choice === NEW_PATIENT} onSelect={() => setChoice(NEW_PATIENT)}>
              <span className="font-semibold text-ink">New patient</span>
              <span className="text-xs text-muted">Create a record from this form</span>
            </PatientChoice>
            {choice && choice !== NEW_PATIENT && (
              <p className="text-xs text-muted">Saved details stay as they are. Only empty details are filled in.</p>
            )}
            {needsAge && (
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <FieldLabel htmlFor="review-age">Age (years)</FieldLabel>
                  <input id="review-age" inputMode="numeric" value={age} onChange={(e) => setAge(e.target.value)} className={inputClass} />
                </div>
                <div>
                  <FieldLabel htmlFor="review-dob">Date of birth</FieldLabel>
                  <input id="review-dob" type="date" max={clinicToday()} value={dob} onChange={(e) => {
                    setDob(e.target.value);
                    const filled = ageFieldFor(e.target.value);
                    if (filled !== null) setAge(filled);
                  }} className={inputClass} />
                </div>
              </div>
            )}
          </fieldset>

          <section className="space-y-3">
            <h3 className={sectionTitle}>Visit</h3>
            <div>
              <FieldLabel htmlFor="review-therapist">Therapist (needed to book)</FieldLabel>
              <select id="review-therapist" value={therapist} onChange={(e) => setTherapist(e.target.value)} className={inputClass}>
                <option value="">Select therapist</option>
                {therapists.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <FieldLabel htmlFor="review-date">Date</FieldLabel>
                <input id="review-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} className={inputClass} />
              </div>
              <div>
                <FieldLabel htmlFor="review-time">Time</FieldLabel>
                <input id="review-time" type="time" value={time} onChange={(e) => setTime(e.target.value)} className={inputClass} />
              </div>
            </div>
          </section>

          {problem && (
            <p role="alert" className="rounded-xl border border-line bg-canvas px-3 py-2 text-sm font-medium text-ink">
              {problem}
            </p>
          )}

          <div className="space-y-2">
            {asked ? (
              <AskBeforeSaving
                lines={asked.lines}
                confirmLabel={asked.confirmLabel}
                busy={!!saving}
                onConfirm={() => accept(true, true)}
                onBack={() => setQuestion(null)}
              />
            ) : (
              <Button className="w-full" disabled={!!saving} onClick={() => accept(true)}>
                {saving === 'book' && <Loader2 className="h-4 w-4 animate-spin" />}
                <span>Add patient and book</span>
              </Button>
            )}
            <Button variant="secondary" className="w-full" disabled={!!saving} onClick={() => accept(false)}>
              {saving === 'add' && <Loader2 className="h-4 w-4 animate-spin" />}
              <span>Add patient only</span>
            </Button>
            {confirmDecline ? (
              <div className="space-y-2 rounded-xl border border-line bg-canvas p-3">
                <p className="text-sm text-ink">
                  Decline this form?{detail.documents.length > 0 && ' Its documents will be removed.'}
                </p>
                <div className="flex gap-2">
                  <Button variant="secondary" disabled={!!saving} onClick={decline}>
                    {saving === 'decline' && <Loader2 className="h-4 w-4 animate-spin" />}
                    <span>Yes, decline</span>
                  </Button>
                  <Button variant="ghost" disabled={!!saving} onClick={() => setConfirmDecline(false)}>
                    Keep it
                  </Button>
                </div>
              </div>
            ) : (
              <Button variant="ghost" className="w-full" disabled={!!saving} onClick={() => setConfirmDecline(true)}>
                Decline
              </Button>
            )}
          </div>
        </>
      )}
    </div>
  );
}

function PatientChoice({ checked, onSelect, children }: { checked: boolean; onSelect: () => void; children: React.ReactNode }) {
  return (
    <label
      className={`flex cursor-pointer items-start gap-3 rounded-xl border p-3 text-sm transition-colors ${
        checked ? 'border-grove bg-grove-wash' : 'border-line bg-card hover:bg-canvas'
      }`}
    >
      <input type="radio" name="patient-choice" checked={checked} onChange={onSelect} className="mt-1 accent-[#1c7a54]" />
      <span className="flex min-w-0 flex-col break-words">{children}</span>
    </label>
  );
}

/** A file on the form. A clinical file shows nothing about itself to staff without Clinical records. */
function DocumentRow({ requestId, doc }: { requestId: string; doc: FormDocument }) {
  const [blob, setBlob] = useState<Blob | null>(null);
  const [busy, setBusy] = useState(false);
  const isImage = doc.file_type.startsWith('image/');

  const open = async () => {
    if (blob) return setBlob(null);
    setBusy(true);
    try {
      const file = await fetchFormDocument(requestId, doc.id);
      if (isImage) {
        setBlob(file);
      } else {
        const url = URL.createObjectURL(file);
        const link = document.createElement('a');
        link.href = url;
        link.download = downloadName(doc.label, doc.file_type);
        link.click();
        window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
      }
    } catch (err: any) {
      toast.error(err?.message || 'Could not open this document. Try again.');
    } finally {
      setBusy(false);
    }
  };

  const Icon = doc.restricted ? FileLock2 : FileText;
  return (
    <li className="space-y-2 rounded-xl border border-line bg-canvas p-3">
      <div className="flex items-center justify-between gap-3">
        <div className="flex min-w-0 items-start gap-2">
          <Icon className="mt-0.5 h-4 w-4 shrink-0 text-muted" aria-hidden="true" />
          <div className="min-w-0">
            <p className="break-words text-sm font-semibold text-ink">{doc.label}</p>
            <p className="text-xs text-muted">
              {doc.restricted
                ? 'A therapist or admin can open it. It will be added to the patient you choose.'
                : `${categoryLabel(doc.category)} · ${formatFileSize(doc.file_size)}`}
            </p>
          </div>
        </div>
        {doc.can_open && (
          <Button type="button" variant="secondary" className="shrink-0 px-3 text-xs md:h-9" onClick={open} disabled={busy}>
            {isImage ? <Eye className="h-3.5 w-3.5" /> : <Download className="h-3.5 w-3.5" />}
            <span>{isImage ? (blob ? 'Hide' : 'View') : 'Download'}</span>
          </Button>
        )}
      </div>
      {blob && <FilePreview blob={blob} name={doc.label} />}
    </li>
  );
}
