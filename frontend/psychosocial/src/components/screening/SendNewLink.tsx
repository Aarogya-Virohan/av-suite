'use client';

import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { toast } from 'sonner';
import { Link2, Loader2 } from 'lucide-react';
import { api } from '@/lib/api';
import type { AssignmentCreated, Patient, SentLink } from '@/lib/types';
import { Button } from '@/components/ui/brand';
import { SlideOver } from '@/components/ui/SlideOver';
import { useCan } from '@/components/staff/session-context';
import { LinkReady } from './AssignDrawer';

function stub(link: SentLink): Patient {
  const [first = '', ...rest] = link.patient_name.split(' ');
  return {
    id: link.patient_id, first_name: first, last_name: rest.join(' '), phone: null, age: null, date_of_birth: null,
    gender: null, status: 'active',
  };
}

/**
 * "Send new link" on a row of the Links list. Same call as "New link" on the
 * patient page. The phone number is only read for staff who may open patients;
 * everyone else copies the link by hand.
 */
export function SendNewLink({ link }: { link: SentLink }) {
  const canSeePatients = useCan('patients.view');
  const qc = useQueryClient();
  const [ready, setReady] = useState<{ created: AssignmentCreated; patient: Patient } | null>(null);

  const send = useMutation({
    mutationFn: async () => {
      const created = await api.post<AssignmentCreated>(`/psychosocial/assignments/${link.id}/link`);
      let patient = stub(link);
      if (canSeePatients) {
        try {
          patient = await api.get<Patient>(`/patients/${link.patient_id}`);
        } catch {
          /* no phone number: the link can still be copied */
        }
      }
      return { created, patient };
    },
    onSuccess: (data) => {
      setReady(data);
      for (const key of ['sent-links', 'link-requests', 'due', 'worklist']) qc.invalidateQueries({ queryKey: [key] });
      qc.invalidateQueries({ queryKey: ['assignments', link.patient_id] });
    },
    onError: (e: Error) => toast.error(e.message),
  });

  return (
    <>
      <Button
        variant="secondary"
        className="h-9"
        onClick={() => send.mutate()}
        disabled={send.isPending}
        aria-label={`Send new link for ${link.patient_name}`}
      >
        {send.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Link2 className="h-4 w-4" />}
        Send new link
      </Button>
      <SlideOver isOpen={ready !== null} onClose={() => setReady(null)} title="New link" subtitle="The previous link has stopped working.">
        {ready ? <LinkReady patient={ready.patient} created={ready.created} /> : null}
      </SlideOver>
    </>
  );
}
