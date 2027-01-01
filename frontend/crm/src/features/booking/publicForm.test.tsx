import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { toast } from 'sonner';
import { apiClient } from '../../lib/api-client';
import { dictionary, staffLanguageName, supportedLang } from '../../lib/i18n';
import { installHindi } from '../../lib/i18n/test-support';
import { patientFormSchema, NAME_NOT_ENGLISH } from '../../lib/schemas';
import { AGE_DOB_MISMATCH } from '../patients/ageDob';
import PublicBookingPage from '../../app/(public)/booking/[clinicSlug]/page';
import { AddPatientSlideOver } from '../patients/components/AddPatientSlideOver';

vi.mock('../../lib/api-client', () => ({ apiClient: { get: vi.fn(), post: vi.fn() }, apiErrorCode: vi.fn(), API_BASE_URL: '' }));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));
vi.mock('next/navigation', () => ({ useParams: () => ({ clinicSlug: 'demo-clinic' }) }));

const choose = async (name: string) => {
  fireEvent.click(screen.getByRole('button', { name: /^(Language|भाषा)$/ }));
  fireEvent.click(await screen.findByRole('option', { name }));
};

const get = vi.mocked(apiClient.get);
const post = vi.mocked(apiClient.post);
const hi = dictionary('hi');
const en = dictionary('en');

const browser = (languages: string[]) => Object.defineProperty(navigator, 'languages', { value: languages, configurable: true });

beforeEach(() => {
  installHindi();
  window.localStorage.clear();
  browser(['en-IN']);
  get.mockResolvedValue({ data: { data: { clinic_id: 'c1', name: 'Demo Physio', logo_url: null, brand_color: null, documents_enabled: true } } } as never);
  post.mockResolvedValue({ data: { data: { id: 'r1' } } } as never);
  URL.createObjectURL = vi.fn(() => 'blob:x');
  URL.revokeObjectURL = vi.fn();
  window.scrollTo = vi.fn();
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

const open = async () => {
  const view = render(<PublicBookingPage />);
  await waitFor(() => expect(view.container.querySelector('#public-patient-first')).toBeTruthy());
  return view;
};

const type = (root: ParentNode, id: string, value: string) =>
  fireEvent.change(root.querySelector(`#public-patient-${id}`)!, { target: { value } });

const fill = (root: ParentNode) => {
  type(root, 'first', 'Asha');
  type(root, 'last', 'Verma');
  type(root, 'age', '34');
  type(root, 'phone', '9876501234');
  type(root, 'complaint', 'घुटने में दर्द');
};

const fieldIds = (root: ParentNode, prefix: string) =>
  Array.from(root.querySelectorAll(`[id^="${prefix}-"]`))
    .map((el) => el.id.slice(prefix.length + 1))
    .sort();

describe('one field definition', () => {
  it('every field of Add Patient is on the public form', async () => {
    const { container } = await open();
    const publicFields = fieldIds(container, 'public-patient');
    cleanup();
    const staff = render(
      <QueryClientProvider client={new QueryClient()}>
        <AddPatientSlideOver isOpen onClose={() => {}} />
      </QueryClientProvider>,
    );
    const staffFields = fieldIds(document.body, 'add-patient');
    expect(staffFields.length).toBeGreaterThanOrEqual(8);
    // The patient picks the language from the page's language menu, so staff get a select for it.
    const staffOnly = ['language'];
    expect(staffFields.filter((f) => !publicFields.includes(f) && !staffOnly.includes(f))).toEqual([]);
    // every input Add Patient registers belongs to one of those fields
    const names = Array.from(document.body.querySelectorAll('form [name]'))
      .map((el) => el.getAttribute('name')!)
      .filter((n) => n !== 'patient-choice');
    for (const name of names) expect(Object.keys(patientFormSchema.shape)).toContain(name);
    staff.unmount();
  });

  it('every message of the shared checks has words in every language', () => {
    const result = patientFormSchema.safeParse({
      first_name: '', last_name: 'आशा', date_of_birth: '2999-01-01', age: '', phone: '12',
      gender: '', chief_complaint: '', referral_source: null, status: 'active',
    });
    const missing = patientFormSchema.safeParse({
      first_name: 'A', last_name: 'B', date_of_birth: '', age: '', phone: '9876501234',
      gender: '', chief_complaint: 'x', referral_source: null, status: 'active',
    });
    const messages = [...(result.error?.issues ?? []), ...(missing.error?.issues ?? [])].map((i) => i.message);
    const mismatch = patientFormSchema.safeParse({
      first_name: 'A', last_name: 'B', date_of_birth: '2021-01-01', age: '19', phone: '9876501234',
      gender: '', chief_complaint: 'x', referral_source: null, status: 'active',
    });
    messages.push(...(mismatch.error?.issues ?? []).map((i) => i.message));
    expect(messages).toContain(AGE_DOB_MISMATCH);
    expect(messages).toContain(NAME_NOT_ENGLISH);
    for (const d of [en, hi]) for (const message of messages) expect(d.fields.errors[message], `${d.code}: ${message}`).toBeTruthy();
  });
});

describe('age and date of birth on the public form', () => {
  // The age filled from a date of birth is relative to clinicToday(), so pin
  // 'now' to a fixed moment; otherwise this assertion goes stale as real
  // today moves on (2006-01-01 is 20 on 2026-12-09, 21 on 2027-01-01).
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-12-09T06:30:00Z'));
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it('stops a mismatch in the patient own language, and fills the age from the date of birth', async () => {
    browser(['hi']);
    const { container } = await open();
    fill(container);
    const dob = container.querySelector('#public-patient-dob') as HTMLInputElement;
    fireEvent.change(dob, { target: { value: '2006-01-01' } });
    expect((container.querySelector('#public-patient-age') as HTMLInputElement).value).toBe('20');
    type(container, 'age', '19');
    fireEvent.change(dob, { target: { value: '2021-01-01' } }); // picked the wrong year
    type(container, 'age', '19');
    fireEvent.click(screen.getByRole('checkbox'));
    fireEvent.click(screen.getByRole('button', { name: hi.submit }));
    expect(await screen.findByText(hi.fields.errors[AGE_DOB_MISMATCH])).toBeTruthy();
    expect(post).not.toHaveBeenCalled();
    await choose('English');
    expect(await screen.findByText('Age and date of birth do not match.')).toBeTruthy();
  });
});

describe('language', () => {
  it('follows the browser, else English', () => {
    expect(supportedLang('hi-IN')).toBe('hi');
    expect(supportedLang('fr-FR')).toBeNull(); // not offered: only English and Hindi are live
    expect(supportedLang('ta-IN')).toBeNull();
    expect(staffLanguageName('hi')).toBe('Hindi');
    expect(staffLanguageName(null)).toBeNull();
  });

  it('opens in Hindi for a Hindi browser and the toggle changes form and errors', async () => {
    browser(['hi-IN']);
    const { container } = await open();
    expect(screen.getByText(hi.fields.complaint)).toBeTruthy();
    expect(screen.getByRole('heading', { name: hi.title })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: hi.submit }));
    expect(await screen.findByText('कृपया अपना पहला नाम लिखें')).toBeTruthy();
    expect(screen.getByText(hi.consentMissing)).toBeTruthy();
    expect(post).not.toHaveBeenCalled();

    await choose('English');
    expect(screen.getByRole('heading', { name: 'Book a visit' })).toBeTruthy();
    expect(await screen.findByText('Please enter your first name')).toBeTruthy();
    expect(document.title).toBe('Book a visit · Demo Physio');
    expect(container.querySelector('#public-patient-first')).toBeTruthy();
  });
});

describe('sending', () => {
  it('without a date: the same patient payload staff send, plus language and consent', async () => {
    browser(['hi']);
    const { container } = await open();
    fill(container);
    fireEvent.click(screen.getByRole('checkbox'));
    fireEvent.click(screen.getByRole('button', { name: hi.submit }));
    expect(await screen.findByText(hi.successNoDate)).toBeTruthy();
    const [url, body] = post.mock.calls[0] as [string, Record<string, unknown>];
    expect(url).toBe('/booking/request?clinic_id=c1');
    expect(body).toMatchObject({
      first_name: 'Asha', last_name: 'Verma', age: 34, date_of_birth: null, phone: '+919876501234',
      gender: null, referral_source: null, preferred_date: null, preferred_time: null,
      preferred_language: 'hi', consent: true, website: null,
    });
    expect(body).not.toHaveProperty('status');
  });

  it('with a date and files: multipart, five patient categories only', async () => {
    const { container } = await open();
    fill(container);
    const input = screen.getByLabelText(en.documents.add);
    expect(input.getAttribute('accept')).toBe('image/*,application/pdf');
    fireEvent.change(input, { target: { files: [new File(['a'], 'mri.pdf', { type: 'application/pdf' })] } });
    const select = screen.getByLabelText('Type of mri.pdf');
    expect(within(select).getAllByRole('option').map((o) => o.textContent)).toEqual([
      'Medical report', 'X-ray or scan', 'Lab test', 'Previous prescription', 'ID proof',
    ]);
    fireEvent.change(select, { target: { value: 'x_ray_scan' } });
    fireEvent.change(screen.getByLabelText('Preferred date'), { target: { value: '2099-01-05' } });
    fireEvent.click(screen.getByRole('checkbox'));
    fireEvent.click(screen.getByRole('button', { name: en.submit }));
    expect(await screen.findByText('The clinic will confirm your visit.')).toBeTruthy();
    const body = post.mock.calls[0][1] as FormData;
    expect(body.getAll('categories')).toEqual(['x_ray_scan']);
    expect((body.get('files') as File).name).toBe('mri.pdf');
    expect(JSON.parse(body.get('data') as string)).toMatchObject({ preferred_date: '2099-01-05', consent: true });
  });

  it('has no preset times: the time is picked on a clock and sent exactly', async () => {
    const { container } = await open();
    fill(container);
    expect(container.querySelector('#visit-slot')).toBeNull();
    expect(screen.queryByRole('option', { name: '10:00 AM' })).toBeNull();
    const time = screen.getByRole('button', { name: /Any time/ }) as HTMLButtonElement;
    expect(time.disabled).toBe(true); // needs a date first
    fireEvent.change(screen.getByLabelText('Preferred date'), { target: { value: '2099-01-05' } });
    expect(time.disabled).toBe(false);
    fireEvent.click(time);
    fireEvent.click(screen.getByRole('button', { name: "11 o'clock" }));
    fireEvent.click(screen.getByRole('button', { name: '20 minutes' }));
    fireEvent.click(screen.getByRole('button', { name: 'AM' }));
    fireEvent.click(screen.getByRole('button', { name: en.clock.set }));
    fireEvent.click(screen.getByRole('checkbox'));
    fireEvent.click(screen.getByRole('button', { name: en.submit }));
    expect(await screen.findByText('The clinic will confirm your visit.')).toBeTruthy();
    expect(post.mock.calls[0][1]).toMatchObject({ preferred_date: '2099-01-05', preferred_time: '11:20' });
    expect(post.mock.calls[0][1]).not.toHaveProperty('preferred_slot');
  });

  it('forgets the time when the date is taken away', async () => {
    const { container } = await open();
    fill(container);
    fireEvent.change(screen.getByLabelText('Preferred date'), { target: { value: '2099-01-05' } });
    fireEvent.click(screen.getByRole('button', { name: /Any time/ }));
    fireEvent.click(screen.getByRole('button', { name: "9 o'clock" }));
    fireEvent.click(screen.getByRole('button', { name: en.clock.set }));
    fireEvent.change(screen.getByLabelText('Preferred date'), { target: { value: '' } });
    fireEvent.click(screen.getByRole('checkbox'));
    fireEvent.click(screen.getByRole('button', { name: en.submit }));
    await screen.findByText(en.successNoDate);
    expect(post.mock.calls[0][1]).toMatchObject({ preferred_date: null, preferred_time: null });
  });

  it('keeps to five files and turns away other types', async () => {
    await open();
    const input = screen.getByLabelText(en.documents.add);
    fireEvent.change(input, { target: { files: [new File(['<svg/>'], 'a.svg', { type: 'image/svg+xml' })] } });
    expect(toast.error).toHaveBeenCalledWith('a.svg is not a photo or PDF.');
    const six = Array.from({ length: 6 }, (_, i) => new File(['a'], `${i}.png`, { type: 'image/png' }));
    fireEvent.change(input, { target: { files: six } });
    expect(screen.getAllByLabelText(/^Type of /)).toHaveLength(5);
    expect(toast.error).toHaveBeenCalledWith('You can add up to 5 files.');
  });

  it('a refusal shows our words, never the server text', async () => {
    post.mockRejectedValue({ message: 'Error code 42', response: { status: 429 } });
    const { container } = await open();
    fill(container);
    fireEvent.click(screen.getByRole('checkbox'));
    fireEvent.click(screen.getByRole('button', { name: en.submit }));
    expect(await screen.findByText(en.errors.tooMany)).toBeTruthy();
    expect(screen.queryByText(/Error code/)).toBeNull();
  });

  it('a clinic that is not active gets a calm message', async () => {
    get.mockRejectedValue({ response: { status: 404 } });
    render(<PublicBookingPage />);
    expect(await screen.findByText('This form is not available right now.')).toBeTruthy();
  });
});
