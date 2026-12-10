'use client';

import type { Patient, PatientConsent } from '@/lib/types';
import { ConsentPanel } from './ConsentPanel';
import { LinkRequests, useLinkRequests } from './LinkRequests';

/** True when this patient has a link request waiting for the clinic. */
export function useOpenRequest(patientId: string): boolean {
  return (useLinkRequests().data ?? []).some((r) => r.patient_id === patientId);
}

/**
 * "Action needed" on the patient page: a waiting link request and a
 * withdrawn consent, the two things staff must answer. The parts stay
 * mounted when nothing is waiting, so a decision's confirmation drawer is
 * not lost when the request leaves the list. The heading shows only while
 * something needs doing.
 */
export function ActionNeeded({
  patient,
  consent,
  show,
}: {
  patient: Patient;
  consent: PatientConsent | undefined;
  show: boolean;
}) {
  return (
    <section aria-labelledby={show ? 'action-h' : undefined} className={show ? 'space-y-3' : undefined}>
      {show ? (
        <h2 id="action-h" className="font-display text-[15.5px] font-bold text-ink">
          Action needed
        </h2>
      ) : null}
      <LinkRequests patientId={patient.id} />
      {consent ? <ConsentPanel patient={patient} consent={consent} /> : null}
    </section>
  );
}
