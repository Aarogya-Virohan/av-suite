import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';
import { User } from '../../types/api';

export const USERS_QUERY_KEY = ['users'];

export function useUsers(enabled = true) {
  return useQuery<User[]>({
    queryKey: USERS_QUERY_KEY,
    queryFn: async () => {
      const res = await apiClient.get('/users');
      const data = res.data?.data;
      if (Array.isArray(data)) return data;
      if (data && Array.isArray(data.items)) return data.items;
      return [];
    },
    enabled,
  });
}

export function useCreateUser() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (values: any) => {
      const res = await apiClient.post('/users', values);
      return res.data?.data || res.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: USERS_QUERY_KEY });
    },
  });
}

export function useDeleteUser() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (userId: string) => {
      const res = await apiClient.delete(`/users/${userId}`);
      return res.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: USERS_QUERY_KEY });
    },
  });
}

export function useUserPermissions(userId: string) {
  return useQuery({
    queryKey: [...USERS_QUERY_KEY, userId, 'permissions'],
    queryFn: async () => {
      if (!userId) return [];
      const res = await apiClient.get(`/users/${userId}/permissions`);
      const data = res.data?.data;
      // The editor sends back the full list on save (PUT replaces every override),
      // so an unexpected shape must be an error, never an empty list.
      if (!Array.isArray(data)) {
        throw new Error('Unexpected response while loading permissions');
      }
      return data;
    },
    enabled: !!userId,
  });
}

export function useUpdateUserPermissions() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ userId, permissions }: { userId: string; permissions: any[] }) => {
      const res = await apiClient.put(`/users/${userId}/permissions`, permissions);
      return res.data?.data || res.data;
    },
    onSuccess: (_, { userId }) => {
      queryClient.invalidateQueries({ queryKey: [...USERS_QUERY_KEY, userId, 'permissions'] });
    },
  });
}

/**
 * D-045: a clinic admin resets a staff member's password. The answer carries a
 * new temporary password that is shown once. `gcTime: 0` keeps the finished
 * request, and the password in it, out of the query cache.
 */
export function useResetUserPassword() {
  return useMutation({
    gcTime: 0,
    mutationFn: async (userId: string) => {
      const res = await apiClient.post(`/users/${encodeURIComponent(userId)}/reset-password`);
      const body = res.data as { temp_password?: unknown; data?: { temp_password?: unknown } | null };
      const password = body?.temp_password ?? body?.data?.temp_password;
      if (typeof password !== 'string' || !password) throw new Error('The server did not return a temporary password. Try again.');
      return password;
    },
  });
}
