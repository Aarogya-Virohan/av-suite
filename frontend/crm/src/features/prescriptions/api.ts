import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';

export function usePrescriptions(patientId: string, enabled = true) {
  return useQuery({
    queryKey: ['prescriptions', patientId],
    queryFn: async () => {
      // This list is paged by page number, at most 100 rows a page.
      const all: any[] = [];
      for (let page = 1; page <= 200; page++) {
        const res = await apiClient.get('/prescriptions', { params: { patient_id: patientId, page, page_size: 100 } });
        const rows = res.data?.data || res.data;
        if (!Array.isArray(rows)) break;
        all.push(...rows);
        if (rows.length === 0 || all.length >= Number(res.data?.meta?.total ?? 0)) break;
      }
      return all;
    },
    enabled: enabled && !!patientId,
    // A 403 (Rx not enabled for this clinic, or no permission) will not
    // change on retry.
    retry: (count, error: any) => error?.response?.status !== 403 && count < 1,
  });
}

export function useCreatePrescription() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (values: any) => {
      const res = await apiClient.post('/prescriptions', values);
      return res.data?.data || res.data;
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['prescriptions'] }),
  });
}

export function useGeneratePrescriptionPdf() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => {
      const res = await apiClient.post(`/prescriptions/${id}/pdf`);
      return res.data?.data || res.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['prescriptions'] });
    },
  });
}
