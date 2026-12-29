import { useQuery, type QueryClient } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';
import { fetchAllPages } from '../../lib/paged';
import type { SoapAssessment } from '../../types/api';

/** A note as the server sends it. The three names are missing on an older server. */
export type SoapNote = SoapAssessment & {
  author_name?: string | null;
  author_works_here?: boolean;
  finished_by_name?: string | null;
};

export const ASSESSMENTS_QUERY_KEY = ['assessments'];

export function useAssessments(patientId: string) {
  return useQuery({
    queryKey: [...ASSESSMENTS_QUERY_KEY, { patientId }],
    queryFn: async () => {
      // Every page: the first one alone hid all notes after the newest 100.
      const items = await fetchAllPages<SoapNote>('/assessments', { patient_id: patientId });
      return { data: items, meta: { total: items.length } };
    },
    enabled: !!patientId,
  });
}

import { useMutation, useQueryClient } from '@tanstack/react-query';

type NoteList = { data: SoapNote[]; meta: { total: number } };

/** Shows a saved note at once, so the page never falls back to the text before the save. */
function putInList(queryClient: QueryClient, saved: SoapNote) {
  if (!saved?.id) return;
  queryClient.setQueryData<NoteList>([...ASSESSMENTS_QUERY_KEY, { patientId: saved.patient_id }], (old) => {
    if (!old) return old;
    const known = old.data.some((n) => n.id === saved.id);
    const data = known ? old.data.map((n) => (n.id === saved.id ? saved : n)) : [saved, ...old.data];
    return { data, meta: { total: data.length } };
  });
}

export function useCreateAssessment() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (values: any) => {
      const res = await apiClient.post('/assessments', values);
      return res.data?.data || res.data;
    },
    onSuccess: (data) => {
      putInList(queryClient, data);
      queryClient.invalidateQueries({ queryKey: ASSESSMENTS_QUERY_KEY });
    },
  });
}

export function useUpdateAssessment() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, values }: { id: string; values: any }) => {
      const res = await apiClient.patch(`/assessments/${id}`, values);
      return res.data?.data || res.data;
    },
    onSuccess: (data) => {
      putInList(queryClient, data);
      queryClient.invalidateQueries({ queryKey: ASSESSMENTS_QUERY_KEY });
    },
    onError: () => {
      // Refused because it changed elsewhere or was finished: fetch what is stored now.
      queryClient.invalidateQueries({ queryKey: ASSESSMENTS_QUERY_KEY });
    },
  });
}
