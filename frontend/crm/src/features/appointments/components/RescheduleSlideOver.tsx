'use client';

import React from 'react';
import { useForm } from 'react-hook-form';
import { toast } from 'sonner';
import { appointmentFormSchema } from '../../../lib/schemas';
import { SlideOver } from '../../../components/ui/SlideOver';
import { useAssignableTherapists, useUpdateAppointment } from '../api';
import { canPerformAction, getCapabilityScope, usePermissionSubscription } from '../../../config/permissions';
import { Loader2 } from 'lucide-react';
import { Appointment } from '../../../types/api';
import { Button, FieldLabel, inputClass } from '../../../components/ui/brand';
import { localDateTimeInputToISO, toLocalDateTimeInput } from '../../../lib/datetime';
import { AskBeforeSaving, visitQuestion, type VisitQuestion } from '../visitCheck';

interface RescheduleSlideOverProps {
  isOpen: boolean;
  onClose: () => void;
  appointment: Appointment | null;
}

interface RescheduleFormValues {
  scheduled_at: string;
  duration_minutes: number;
  therapist_id: string;
}

export function RescheduleSlideOver({ isOpen, onClose, appointment }: RescheduleSlideOverProps) {
  const updateAppointment = useUpdateAppointment();

  // The server lets only a user with access to all appointments hand a visit to
  // someone else, and the therapist list needs the right to book.
  usePermissionSubscription();
  const mayReassign = getCapabilityScope('appointments.edit') === 'all' && canPerformAction('createAppointment');
  const { data: listed = [], isError: therapistsFailed } = useAssignableTherapists(isOpen && !!appointment && mayReassign);
  // A therapist who has left is not in the list, but the visit is still theirs.
  const therapists =
    !appointment || listed.some((t) => t.id === appointment.therapist_id)
      ? listed
      : [{ id: appointment.therapist_id, name: appointment.therapist_name || 'Current therapist' }, ...listed];

  const getDefaultDateTime = () => (appointment?.scheduled_at ? toLocalDateTimeInput(appointment.scheduled_at) : '');

  const {
    register,
    handleSubmit,
    reset,
    watch,
    formState: { errors },
  } = useForm<RescheduleFormValues>({
    defaultValues: {
      scheduled_at: getDefaultDateTime(),
      duration_minutes: appointment?.duration_minutes || 30,
      therapist_id: appointment?.therapist_id ?? '',
    },
  });

  // What to ask before saving, for exactly the values it was checked with.
  const [question, setQuestion] = React.useState<(VisitQuestion & { key: string }) | null>(null);
  const [checking, setChecking] = React.useState(false);
  // Closing the drawer while the check runs must not move the visit.
  const session = React.useRef(0);
  const keyOf = (values: RescheduleFormValues) => `${values.scheduled_at}|${values.duration_minutes}|${values.therapist_id}`;
  const asked = question?.key === keyOf(watch()) ? question : null;
  const busy = checking || updateAppointment.isPending;

  // Reset form when appointment changes
  React.useEffect(() => {
    session.current += 1;
    setQuestion(null);
    setChecking(false);
    reset({
      scheduled_at: getDefaultDateTime(),
      duration_minutes: appointment?.duration_minutes || 30,
      therapist_id: appointment?.therapist_id ?? '',
    });
  }, [appointment, reset]);

  /** Only what the person changed, so an untouched value is never rewritten. */
  const changesOf = (values: RescheduleFormValues) => ({
    ...(values.scheduled_at !== getDefaultDateTime() ? { scheduled_at: localDateTimeInputToISO(values.scheduled_at) } : {}),
    ...(values.duration_minutes !== appointment?.duration_minutes ? { duration_minutes: values.duration_minutes } : {}),
    ...(mayReassign && values.therapist_id && values.therapist_id !== appointment?.therapist_id ? { therapist_id: values.therapist_id } : {}),
  });

  const onSubmit = async (values: RescheduleFormValues) => {
    if (!appointment) return;
    if (Object.keys(changesOf(values)).length === 0) {
      toast.info('Nothing was changed');
      onClose();
      return;
    }
    const current = session.current;
    setChecking(true);
    const found = await visitQuestion({
      therapistId: (mayReassign && values.therapist_id) || appointment.therapist_id,
      startISO: localDateTimeInputToISO(values.scheduled_at),
      minutes: values.duration_minutes,
      exceptId: appointment.id,
      timeChanged: values.scheduled_at !== getDefaultDateTime(),
    });
    if (session.current !== current) return;
    setChecking(false);
    if (found) {
      setQuestion({ key: keyOf(values), ...found });
      return;
    }
    await save(values);
  };

  const save = async (values: RescheduleFormValues) => {
    if (!appointment) return;
    try {
      await updateAppointment.mutateAsync({ id: appointment.id, data: changesOf(values) });
      toast.success('Appointment rescheduled successfully');
      reset();
      onClose();
    } catch (err: any) {
      console.error(err);
      toast.error(err?.message || 'Could not reschedule the visit. Please try again.');
    }
  };

  if (!appointment) return null;

  return (
    <SlideOver isOpen={isOpen} onClose={onClose} title="Reschedule Appointment" subtitle={`Reschedule for ${appointment.patient_name || 'patient'}`}>
      <form onSubmit={handleSubmit(onSubmit)} className="space-y-6" noValidate>
        <div className="space-y-4">
          <div>
            <FieldLabel htmlFor="rs-time">New Date & Time *</FieldLabel>
            <input
              {...register('scheduled_at', { required: 'Date and time are required' })}
              id="rs-time"
              type="datetime-local"
              className={inputClass}
            />
            {errors.scheduled_at && <p className="mt-1.5 text-xs font-medium text-danger">{errors.scheduled_at.message}</p>}
          </div>

          <div>
            <FieldLabel htmlFor="rs-duration">Duration (Minutes) *</FieldLabel>
            <input
              {...register('duration_minutes', {
                valueAsNumber: true,
                // An old visit may be shorter or longer; only a new length is checked.
                validate: (value) => {
                  if (value === appointment.duration_minutes) return true;
                  const checked = appointmentFormSchema.shape.duration_minutes.safeParse(value);
                  return checked.success || checked.error.issues[0].message;
                },
              })}
              id="rs-duration"
              type="number"
              min={15}
              max={480}
              step={15}
              className={inputClass}
            />
            {errors.duration_minutes && <p className="mt-1.5 text-xs font-medium text-danger">{errors.duration_minutes.message}</p>}
          </div>

          {mayReassign && (
            <div>
              <FieldLabel htmlFor="rs-therapist">Therapist</FieldLabel>
              <select {...register('therapist_id')} id="rs-therapist" className={inputClass}>
                {therapists.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                  </option>
                ))}
              </select>
              {therapistsFailed && (
                <p className="mt-1.5 text-xs font-medium text-danger">Could not load therapists. Close and open the form again.</p>
              )}
            </div>
          )}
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
              <span>Confirm Reschedule</span>
            </Button>
          </div>
        )}
      </form>
    </SlideOver>
  );
}
