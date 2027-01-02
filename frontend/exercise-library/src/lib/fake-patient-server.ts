/** Test only (same as the CRM's fakePatientServer): GET /patients of a clinic with 103 patients, searched and paged like the server. */
import type { Patient } from '@/types/exercise';

export type FakePatient = Patient & { created_at: string };

const person = (n: number, first: string, last: string, phone: string | null): FakePatient =>
  ({
    id: `p${n}`,
    first_name: first,
    last_name: last,
    phone,
    display_number: n,
    created_at: new Date(Date.UTC(2026, 0, 1, 0, n)).toISOString(),
  }) as FakePatient;

/** 103 -> "Dz": letters only, as real names are, so a number never matches a name. */
export const tag = (n: number) => String.fromCharCode(65 + Math.floor(n / 26), 97 + (n % 26));

export const PATIENTS: FakePatient[] = [
  person(1, 'Oldest', 'Zaveri', '+919812300001'),
  person(2, 'Asha', 'Rao', '+919812300002'),
  person(3, 'Asha', 'Rao', '+919812300003'),
  person(4, 'Mononym', '', null),
  ...Array.from({ length: 99 }, (_, i) => person(i + 5, 'Patient', tag(i + 5), `+9198765${String(i + 5).padStart(5, '0')}`)),
];

export function searchPatients(all: FakePatient[], params: Record<string, unknown> = {}) {
  const term = String(params.search ?? '').trim();
  let found = all;
  if (term) {
    const phoneLike = /^\+?[\d\s()-]+$/.test(term);
    const digits = term.replace(/\D/g, '');
    const plain = /^\d+$/.test(term);
    found = all.filter(
      (p) =>
        `${p.first_name} ${p.last_name}`.toLowerCase().includes(term.toLowerCase()) ||
        (phoneLike && (!plain || term.length >= 7) && !!p.phone && p.phone.replace(/\D/g, '').includes(digits)) ||
        (plain && p.display_number === Number(term)),
    );
  }
  const size = Number(params.page_size ?? 20);
  const page = Number(params.page ?? 1);
  const rows = [...found].sort((a, b) => b.created_at.localeCompare(a.created_at)).slice((page - 1) * size, page * size);
  return { data: { data: rows, meta: { total: found.length, page, page_size: size } } };
}
