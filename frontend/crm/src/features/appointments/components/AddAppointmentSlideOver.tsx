'use client';

import React from 'react';
import { useController, useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { toast } from 'sonner';
import { SlideOver } from '../../../components/ui/SlideOver';
import { appointmentFormSchema, AppointmentFormValues } from '../../../lib/schemas';
import { useAppointmentList, useAssignableTherapists, useCreateAppointment } from '../api';
import { addDays, APPOINTMENTS_DAY_LIMIT, overlapping } from '../listing';
import { AskBeforeSaving, clashLines, pastLines, visitQuestion, type VisitQuestion } from '../visitCheck';
import { PatientSearchField } from '../../patients/components/PatientSearchField';
import { hasCapability } from '../../../config/permissions';
import { AlertTriangle, Loader2 } from 'lucide-react';
import { Button, FieldLabel, inputClass } from '../../../components/ui/brand';
import { localDateTimeInputToISO, localToday, toLocalDateTimeInput } from '../../../lib/datetime';
import { cn } from '../../../lib/cn';
import { ROLE_LABEL } from '../../../lib/workspaces';

interface AddAppointmentSlideOverProps {
  isOpen: boolean;
  /** YYYY-MM-DD picked on the Appointments page; future days default to 10:00. */
  defaultDate?: string | null;
  onClose: () => void;
}

/** Next quarter hour from now, local time. */
function nextQuarterHour(): string {
  const d = new Date();
  d.setSeconds(0, 0);
  d.setMinutes(Math.ceil((d.getMinutes() + 1) / 15) * 15);
  return toLocalDateTimeInput(d);
}

const errorText = 'mt-1.5 text-xs font-medium text-danger';

/*
 * Fixes (verified on the old drawer, browser in Asia/Kolkata):
 * - Picking 10:00 stored 10:00 UTC, shown as 3:30 pm: the datetime-local value
 *   was sent without a time zone. It is now converted to UTC ISO.
 * - The default time was UTC (10:20 pm the previous day at 03:50 IST).
 * - Patient and therapist defaults were read before the lists loaded, so the
 *   form held '' while the dropdown showed a name; submit failed, and the
 *   therapist error was never shown (nothing happened on click). Both now
 *   start on an explicit "Select ..." option and show their errors.
 * - "Appointment Type" was removed: appointments have no such column, so the
 *   value was silently dropped (L-19).
 */
export function AddAppointmentSlideOver({ isOpen, onClose, defaultDate }: AddAppointmentSlideOverProps) {
  const createAppointment = useCreateAppointment();

  // Only when the drawer is open: it is mounted on the Appointments page all
  // the time, and the old GET /users ran (and failed with 403) on every visit.
  const { data: therapists = [], isError: therapistsFailed } = useAssignableTherapists(
    isOpen && hasCapability('appointments.create'),
  );

  const {
    register,
    handleSubmit,
    watch,
    reset,
    setValue,
    control,
    formState: { errors },
  } = useForm<AppointmentFormValues>({
    resolver: zodResolver(appointmentFormSchema),
    defaultValues: {
      patient_id: '',
      therapist_id: '',
      appointment_type: 'consultation',
      scheduled_at: '',
      duration_minutes: 30,
      status: 'scheduled',
      source: 'manual',
    },
  });

  // Registered here, ahead of the fields below, so that a missing patient is
  // the first error to take the focus.
  const { field: patientField } = useController({ control, name: 'patient_id' });

  // What to ask before saving, for exactly the values it was checked with: a
  // change in the form withdraws the question.
  const [question, setQuestion] = React.useState<(VisitQuestion & { key: string }) | null>(null);
  const [checking, setChecking] = React.useState(false);
  // Closing the drawer while the check runs must not book the visit.
  const session = React.useRef(0);

  // Fresh default time each time the drawer opens.
  React.useEffect(() => {
    session.current += 1;
    setQuestion(null);
    setChecking(false);
    if (isOpen) {
      reset({
        patient_id: '',
        therapist_id: '',
        appointment_type: 'consultation',
        scheduled_at: defaultDate && defaultDate > localToday() ? `${defaultDate}T10:00` : nextQuarterHour(),
        duration_minutes: 30,
        status: 'scheduled',
        source: 'manual',
      });
    }
  }, [isOpen, reset, defaultDate]);

  const selectedTherapist = watch('therapist_id');
  // Own scope gets only the user; choose it so a therapist need not pick themself.
  const onlyTherapist = therapists.length === 1 ? therapists[0].id : null;
  React.useEffect(() => {
    if (isOpen && onlyTherapist && !selectedTherapist) setValue('therapist_id', onlyTherapist);
  }, [isOpen, onlyTherapist, selectedTherapist, setValue]);
  const selectedTime = watch('scheduled_at');
  const selectedDuration = watch('duration_minutes');

  // Soft double-booking warning. The chosen therapist's appointments from the
  // day before to the day after are read from the server (India days), so a
  // visit crossing midnight is caught too. It used to check the 100 oldest
  // appointments of the clinic, which missed every clash once a clinic had
  // more than 100 (D-028).
  const selectedDay = /^\d{4}-\d{2}-\d{2}T/.test(selectedTime || '') ? selectedTime.slice(0, 10) : null;
  const { data: nearbyResponse } = useAppointmentList(
    {
      start_date: selectedDay ? addDays(selectedDay, -1) : undefined,
      end_date: selectedDay ? addDays(selectedDay, 1) : undefined,
      therapist: selectedTherapist || undefined,
      order: 'asc',
      offset: 0,
      limit: APPOINTMENTS_DAY_LIMIT,
    },
    isOpen && !!selectedTherapist && !!selectedDay,
  );
  const clashes =
    selectedTherapist && selectedDay
      ? overlapping(
          nearbyResponse?.data ?? [],
          selectedTherapist,
          localDateTimeInputToISO(selectedTime),
          Number(selectedDuration) || 30,
        )
      : [];
  const hints = [...(selectedDay ? pastLines(localDateTimeInputToISO(selectedTime)) : []), ...clashLines(clashes)];

  const keyOf = (therapist: string, time: string, minutes: number) => `${therapist}|${time}|${minutes}`;
  const asked = question?.key === keyOf(selectedTherapist, selectedTime, selectedDuration) ? question : null;
  const busy = checking || createAppointment.isPending;

  const onSubmit = async (values: AppointmentFormValues) => {
    const current = session.current;
    setChecking(true);
    const found = await visitQuestion({
      therapistId: values.therapist_id,
      startISO: localDateTimeInputToISO(values.scheduled_at),
      minutes: values.duration_minutes,
    });
    if (session.current !== current) return;
    setChecking(false);
    if (found) {
      setQuestion({ key: keyOf(values.therapist_id, values.scheduled_at, values.duration_minutes), ...found });
      return;
    }
    await save(values);
  };

  const save = async (values: AppointmentFormValues) => {
    try {
      await createAppointment.mutateAsync({ ...values, scheduled_at: localDateTimeInputToISO(values.scheduled_at) });
      toast.success('Appointment scheduled successfully');
      onClose();
    } catch (err: any) {
      console.error(err);
      toast.error(err?.message || 'Could not book the visit. Please try again.');
    }
  };

  return (
    <SlideOver isOpen={isOpen} onClose={onClose} title="Book Appointment" subtitle="Schedule patient visit & provider slot">
      <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
        {hints.length > 0 && !asked && (
          <div className="flex items-center gap-2 rounded-xl border border-warn/30 bg-warn-wash p-3 text-xs font-medium text-warn">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span className="min-w-0 [overflow-wrap:anywhere]">{hints.join(' ')}</span>
          </div>
        )}

        <PatientSearchField
          id="apt-patient"
          label="Patient *"
          value={patientField.value}
          onChange={patientField.onChange}
          onBlur={patientField.onBlur}
          buttonRef={patientField.ref}
          error={errors.patient_id?.message}
        />

        <div>
          <FieldLabel htmlFor="apt-therapist">Therapist / Provider *</FieldLabel>
          <select id="apt-therapist" {...register('therapist_id')} className={cn(inputClass, errors.therapist_id && 'border-danger')}>
            <option value="">Select therapist…</option>
            {therapists.map((u) => (
              <option key={u.id} value={u.id}>
                {u.name} ({ROLE_LABEL[u.role] ?? u.role})
              </option>
            ))}
          </select>
          {errors.therapist_id && <p className={errorText}>{errors.therapist_id.message}</p>}
          {therapistsFailed && <p className={errorText}>Could not load therapists. Close and open the form again.</p>}
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div className="min-w-0">
            <FieldLabel htmlFor="apt-time">Date & Time *</FieldLabel>
            <input
              id="apt-time"
              {...register('scheduled_at')}
              type="datetime-local"
              className={cn(inputClass, errors.scheduled_at && 'border-danger')}
            />
            {errors.scheduled_at && <p className={errorText}>{errors.scheduled_at.message}</p>}
          </div>

          <div className="min-w-0">
            <FieldLabel htmlFor="apt-duration">Duration (mins)</FieldLabel>
            <input
              id="apt-duration"
              {...register('duration_minutes', { valueAsNumber: true })}
              type="number"
              min={15}
              max={480}
              step={15}
              className={cn(inputClass, errors.duration_minutes && 'border-danger')}
            />
            {errors.duration_minutes && <p className={errorText}>{errors.duration_minutes.message}</p>}
          </div>
        </div>

        {asked ? (
          <AskBeforeSaving
            lines={asked.lines}
            confirmLabel={asked.confirmLabel}
            busy={busy}
            onConfirm={handleSubmit(save)}
            onBack={() => setQuestion(null)}
          />
        ) : (
          <div className="flex flex-wrap items-center justify-end gap-3 border-t border-line pt-4">
            <Button type="button" variant="ghost" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" className="whitespace-nowrap" disabled={busy}>
              {busy && <Loader2 className="h-4 w-4 animate-spin" />}
              <span>Book Appointment</span>
            </Button>
          </div>
        )}
      </form>
    </SlideOver>
  );
}
