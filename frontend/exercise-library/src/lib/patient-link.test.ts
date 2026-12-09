import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

async function load(basePath = '/exercises') {
  vi.resetModules();
  vi.stubEnv('NEXT_PUBLIC_BASE_PATH', basePath);
  return import('./patient-link');
}

const ID = '3f2b6c1e-8a4d-4c55-9a1e-0b7d2f6c9e11';

function fakeWindow(search: string, store: Record<string, string> = {}) {
  const storage = {
    getItem: (k: string) => (k in store ? store[k] : null),
    setItem: (k: string, v: string) => {
      store[k] = v;
    },
    removeItem: (k: string) => {
      delete store[k];
    },
  };
  vi.stubGlobal('window', { location: { search }, sessionStorage: storage });
  return store;
}

beforeEach(() => vi.unstubAllEnvs());
afterEach(() => vi.unstubAllGlobals());

describe('patient from the CRM link', () => {
  it('reads a valid patient_id and ignores anything that is not an id', async () => {
    const { patientFromSearch } = await load();
    expect(patientFromSearch(`?patient_id=${ID}&return=/crm/patients/${ID}`)).toBe(ID);
    expect(patientFromSearch('?patient_id=../../x')).toBeNull();
    expect(patientFromSearch('?patient_id=')).toBeNull();
    expect(patientFromSearch('')).toBeNull();
  });

  it('reads the patient from the current address, nothing is stored', async () => {
    const store = fakeWindow(`?patient_id=${ID}`);
    const { resolveLockedPatient } = await load();
    expect(resolveLockedPatient()).toBe(ID);
    expect(store).toEqual({});
  });

  it('opened on its own, even after a patient was opened earlier, there is no locked patient', async () => {
    const { resolveLockedPatient } = await load();
    fakeWindow(`?patient_id=${ID}`);
    expect(resolveLockedPatient()).toBe(ID);
    fakeWindow('');
    expect(resolveLockedPatient()).toBeNull();
  });
});

describe('login round trip', () => {
  it('the standalone login keeps the full address (patient_id and return) as next', async () => {
    const { loginPathFor, safeLoginNext } = await load('');
    const here = `/?patient_id=${ID}&return=${encodeURIComponent('/crm/patients/' + ID)}`;
    const login = loginPathFor(here);
    expect(login).toBe(`/login?next=${encodeURIComponent(here)}`);
    expect(safeLoginNext(new URLSearchParams(login.split('?')[1]).get('next'))).toBe(here);
  });

  it('refuses a next that leaves the app', async () => {
    const { safeLoginNext } = await load('');
    for (const bad of ['//evil.com', 'https://evil.com', '/\\evil', 'javascript:alert(1)', '/login', null]) {
      expect(safeLoginNext(bad as string | null)).toBe('/');
    }
  });
});
