import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';
import { Patient, PatientStatus } from '../../types/api';
import { PatientFormValues } from '../../lib/schemas';
import { useAuthStore } from '../../store';
import { fetchAllPages } from '../../lib/paged';
import { formatPatientNumber, normalizePatientSearch } from '../../lib/patientNumber';

export const PATIENTS_QUERY_KEY = ['patients'];

/** status filters on the server (whole list, not one page); omit for all statuses. */
export function usePatients(
  search?: string,
  page = 1,
  page_size = 10,
  enabled = true,
  status?: PatientStatus,
  /** Allowlisted sort and the other server-side filters (therapist, start_date, end_date). */
  list: { sort?: string; order?: 'asc' | 'desc'; therapist?: string; start_date?: string; end_date?: string } = {},
) {
  return useQuery({
    queryKey: [...PATIENTS_QUERY_KEY, { search, page, page_size, status, ...list }],
    queryFn: async () => {
      const res = await apiClient.get('/patients', {
        params: { search: search ? normalizePatientSearch(search) || undefined : undefined, page, page_size, status: status || undefined, ...list },
      });
      return res.data as { data: Patient[]; meta: { total: number; page: number; page_size: number } };
    },
    enabled,
  });
}

async function fetchPatient(id: string): Promise<Patient | null> {
  const res = await apiClient.get(`/patients/${id}`);
  return res.data?.data || res.data || null;
}

export function usePatient(id: string, enabled = true) {
  return useQuery<Patient | null>({
    queryKey: [...PATIENTS_QUERY_KEY, id],
    queryFn: () => fetchPatient(id),
    enabled: enabled && !!id,
  });
}

export function useCreatePatient() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (values: PatientFormValues) => {
      const res = await apiClient.post('/patients', values);
      return res.data?.data || res.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: PATIENTS_QUERY_KEY });
    },
  });
}

/** The patient as it is on the server now; the page behind shows it too. */
export function useReloadPatient() {
  const queryClient = useQueryClient();
  return (id: string) => queryClient.fetchQuery({ queryKey: [...PATIENTS_QUERY_KEY, id], queryFn: () => fetchPatient(id), staleTime: 0 });
}

export function useUpdatePatient() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({ id, values, expectedUpdatedAt }: { id: string; values: Partial<PatientFormValues>; expectedUpdatedAt?: string }) => {
      const res = await apiClient.patch(`/patients/${id}`, expectedUpdatedAt ? { ...values, expected_updated_at: expectedUpdatedAt } : values);
      return res.data?.data || res.data;
    },
    onSuccess: (saved: Patient, { id }) => {
      // Shown at once, so an edit opened right after this one starts from the new version.
      if (saved?.updated_at) queryClient.setQueryData([...PATIENTS_QUERY_KEY, id], saved);
      queryClient.invalidateQueries({ queryKey: PATIENTS_QUERY_KEY });
    },
  });
}

export function useDeletePatient() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (id: string) => {
      const res = await apiClient.delete(`/patients/${id}`);
      return res.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: PATIENTS_QUERY_KEY });
    },
  });
}

export const PATIENT_DOCUMENTS_QUERY_KEY = ['patient-documents'];

export function usePatientDocuments(patientId: string) {
  return useQuery({
    queryKey: [...PATIENT_DOCUMENTS_QUERY_KEY, patientId],
    queryFn: async () => {
      // Every page: the API gives 100 at a time when it is not asked for more.
      const items = await fetchAllPages<any>(`/patients/${patientId}/documents`);
      return { items, total: items.length, offset: 0, limit: items.length };
    },
    enabled: !!patientId,
  });
}

export function useUploadPatientDocument() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({
      patientId,
      payload,
    }: {
      patientId: string;
      payload: FormData;
    }) => {
      const res = await apiClient.post(`/patients/${patientId}/documents`, payload, {
        headers: {
          'Content-Type': 'multipart/form-data',
        },
      });
      return res.data?.data || res.data;
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({
        queryKey: [...PATIENT_DOCUMENTS_QUERY_KEY, variables.patientId],
      });
    },
  });
}

export function useRemovePatientDocument() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ documentId }: { documentId: string; patientId: string }) => {
      await apiClient.delete(`/documents/${documentId}`);
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({ queryKey: [...PATIENT_DOCUMENTS_QUERY_KEY, variables.patientId] });
    },
  });
}

/** Case ID formatter for this clinic: display_number -> "SPC-000123" (CRM-1). */
export function usePatientCaseId() {
  const clinicName = useAuthStore((s) => s.clinic?.name);
  const code = useAuthStore((s) => s.clinic?.code);
  return (displayNumber: number | null | undefined) => formatPatientNumber(displayNumber, clinicName, code);
}
