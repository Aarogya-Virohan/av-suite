import { useQuery } from '@tanstack/react-query';
import { useAuthStore } from '../../store';
import { fetchAetherStatus } from './api';

const DEFAULT_MAX_QUESTION_CHARACTERS = 1000;

export interface AetherStatus {
  /** null while nothing is known: still loading, the request failed, or no access. */
  available: boolean | null;
  maxQuestionCharacters: number;
}

/**
 * Assistant status, shared by the sidebar, the home page, the assistant page and
 * the chat, so one request serves all of them. Only users with assistant.use ask.
 */
export function useAetherStatus(): AetherStatus {
  const clinicId = useAuthStore((s) => s.clinicId);
  const permission = useAuthStore((s) => s.capabilities?.['assistant.use']);
  const { data } = useQuery({
    queryKey: ['aether-status', clinicId],
    queryFn: fetchAetherStatus,
    enabled: permission === 'all' || permission === 'own',
    staleTime: 60_000,
    retry: false,
    refetchOnWindowFocus: false,
  });
  return {
    available: data ? Boolean(data.available) : null,
    maxQuestionCharacters: data?.max_question_characters ?? DEFAULT_MAX_QUESTION_CHARACTERS,
  };
}
