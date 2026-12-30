import { create } from 'zustand';
import { UserRole } from '../types/api';
import { getStoredToken, parseJwt, clearStoredTokens, markSessionOver } from '../lib/auth';
import { apiClient } from '../lib/api-client';
import { forgetSaves } from '../lib/api-client-once';
import { formatPersonName } from '../lib/person-name';

export interface ClinicBranding {
  id: string;
  name: string;
  /** Public booking slug (from /auth/me). Older backends do not send it. */
  slug?: string | null;
  /** Prefix of the Patient ID (clinics.code), e.g. "ADP". Older backends do not send it. */
  code?: string | null;
  branding_logo_url: string | null;
  branding_color: string | null;
  /* Clinic profile for invoice headers (D-026). Older backends do not send them. */
  address_line?: string | null;
  city?: string | null;
  state?: string | null;
  pincode?: string | null;
  phone?: string | null;
  email?: string | null;
  registration_number?: string | null;
  gstin?: string | null;
  authorised_person?: string | null;
}

interface AuthState {
  token: string | null;
  userId: string | null;
  clinicId: string | null;
  role: UserRole | null;
  /** The signed-in user's login email (from /auth/me). */
  email: string | null;
  /** The signed-in person's name with their title, e.g. "Dr. Asha Rao" (from /auth/me). */
  userName: string | null;
  /** D-045: first sign-in with a temporary password. Nothing else in the CRM is usable until it is changed. */
  mustChangePassword: boolean;
  /** AUTH-b: the clinic asks this person for two-step sign-in and it is not on yet. Only setup is usable. */
  twoStepSetupRequired: boolean;
  isAuthenticated: boolean;
  capabilities: Record<string, string>;
  clinic: ClinicBranding | null;
  setToken: (token: string, refreshToken?: string) => void;
  setMustChangePassword: (value: boolean) => void;
  setTwoStepSetupRequired: (value: boolean) => void;
  initializeFromStorage: () => void;
  fetchMe: () => Promise<void>;
  logout: () => void;
}

interface UiState {
  isSidebarOpen: boolean;
  toggleSidebar: () => void;
  setSidebarOpen: (isOpen: boolean) => void;
  theme: 'light' | 'dark';
  setTheme: (theme: 'light' | 'dark') => void;
}

export const useAuthStore = create<AuthState>((set) => ({
  token: null,
  userId: null,
  clinicId: null,
  role: null,
  email: null,
  userName: null,
  mustChangePassword: false,
  twoStepSetupRequired: false,
  isAuthenticated: false,
  capabilities: {},
  clinic: null,
  setMustChangePassword: (value: boolean) => set({ mustChangePassword: value }),
  setTwoStepSetupRequired: (value: boolean) => set({ twoStepSetupRequired: value }),
  setToken: (token: string) => {
    markSessionOver(false);
    const claims = parseJwt(token);
    set({
      token,
      userId: claims?.sub || null,
      clinicId: claims?.clinic_id || null,
      role: claims?.role ?? null,
      isAuthenticated: true,
    });
    useAuthStore.getState().fetchMe();
  },
  initializeFromStorage: () => {
    const token = getStoredToken();
    if (token) {
      const claims = parseJwt(token);
      if (claims) {
        markSessionOver(false);
        set({
          token,
          userId: claims.sub,
          clinicId: claims.clinic_id,
          role: claims.role,
          isAuthenticated: true,
        });
        useAuthStore.getState().fetchMe();
        return;
      }
    }
    set({
      token: null,
      userId: null,
      clinicId: null,
      role: null,
      email: null,
      userName: null,
      mustChangePassword: false,
      twoStepSetupRequired: false,
      capabilities: {},
      clinic: null,
      isAuthenticated: false,
    });
  },
  fetchMe: async () => {
    try {
      const res = await apiClient.get('/auth/me');
      const data = res.data?.data || res.data;
      if (data) {
        const mustChange = data.user?.must_change_password ?? data.must_change_password;
        set({
          userId: data.user?.id || null,
          clinicId: data.user?.clinic_id || null,
          role: data.user?.role || null,
          email: data.user?.email || null,
          userName: formatPersonName(data.user?.name_prefix, data.user?.first_name, data.user?.last_name) || null,
          // A missing flag (older backend, or an answer without it) leaves the current value alone.
          ...(typeof mustChange === 'boolean' ? { mustChangePassword: mustChange } : {}),
          clinic: data.clinic || null,
          capabilities: data.capabilities || {},
          isAuthenticated: true,
        });
        if (data.clinic?.branding_color && typeof document !== 'undefined') {
          document.documentElement.style.setProperty('--brand-navy', data.clinic.branding_color);
        }
      }
    } catch (e) {
      console.error('Failed to fetch user permissions and clinic info', e);
    }
  },
  logout: () => {
    clearStoredTokens();
    markSessionOver(true);
    forgetSaves();
    set({
      token: null,
      userId: null,
      clinicId: null,
      role: null,
      email: null,
      userName: null,
      mustChangePassword: false,
      twoStepSetupRequired: false,
      capabilities: {},
      clinic: null,
      isAuthenticated: false,
    });
  },
}));

export const useUiStore = create<UiState>((set) => ({
  isSidebarOpen: true,
  toggleSidebar: () => set((state) => ({ isSidebarOpen: !state.isSidebarOpen })),
  setSidebarOpen: (isOpen) => set({ isSidebarOpen: isOpen }),
  theme: 'light',
  setTheme: (theme) => set({ theme }),
}));
