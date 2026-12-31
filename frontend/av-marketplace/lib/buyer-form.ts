// The details of a new clinic (docs/marketplace/SUBSCRIPTIONS_API.md, section 3).
import { STATES } from './states';

export interface BuyerForm {
  clinic_name: string; first_name: string; last_name: string; email: string; email_again: string; phone: string;
  address: string; city: string; state: string; pincode: string; gstin: string;
}
export type FormField = keyof BuyerForm;
export type FormErrors = Partial<Record<FormField, string>>;

export const EMPTY_FORM: BuyerForm = { clinic_name: '', first_name: '', last_name: '', email: '', email_again: '', phone: '', address: '', city: '', state: '', pincode: '', gstin: '' };

/** In the order of the page. */
export const FIELDS: { name: FormField; label: string; max: number; autoComplete: string; type?: string; inputMode?: 'numeric' | 'email' | 'tel'; hint?: string }[] = [
  { name: 'clinic_name', label: 'Clinic name', max: 255, autoComplete: 'organization' },
  { name: 'first_name', label: 'First name', max: 100, autoComplete: 'given-name' },
  { name: 'last_name', label: 'Last name', max: 100, autoComplete: 'family-name' },
  { name: 'email', label: 'Email', max: 255, autoComplete: 'email', type: 'email', hint: 'We send your sign-in details to this address.' },
  { name: 'email_again', label: 'Email once more', max: 255, autoComplete: 'off', type: 'email' },
  { name: 'phone', label: 'Mobile number', max: 20, autoComplete: 'tel', type: 'tel' },
  { name: 'address', label: 'Clinic address', max: 500, autoComplete: 'street-address' },
  { name: 'city', label: 'City', max: 120, autoComplete: 'address-level2' },
  { name: 'state', label: 'State', max: 120, autoComplete: 'address-level1' },
  { name: 'pincode', label: 'PIN code', max: 6, autoComplete: 'postal-code', inputMode: 'numeric' },
  { name: 'gstin', label: 'GSTIN (optional)', max: 15, autoComplete: 'off', hint: 'Leave this empty if your clinic has none.' },
];

const NEEDED: FormErrors = {
  clinic_name: 'Enter the name of your clinic.',
  first_name: 'Enter your first name.',
  last_name: 'Enter your last name.',
  email: 'Enter your email address.',
  email_again: 'Enter your email address once more.',
  phone: 'Enter your mobile number.',
  address: 'Enter the address of your clinic.',
  city: 'Enter your city.',
  state: 'Choose your state from the list.',
  pincode: 'Enter your PIN code.',
};

/** Also used when the API does not accept a field. */
export const FIELD_PROBLEM: FormErrors = {
  ...NEEDED,
  email: 'Enter a full email address, for example name@example.com.',
  email_again: 'The two email addresses are not the same.',
  phone: 'Enter a valid mobile number, for example 98765 43210.',
  pincode: 'Enter the 6 digits of your PIN code.',
  gstin: 'Check the GSTIN. It has 15 letters and digits and must match your state.',
};

/** The API takes digits, with or without + and country code. */
const phoneOf = (value: string) => value.replace(/[\s().-]/g, '');
const sameEmail = (form: BuyerForm) => form.email.trim().toLowerCase() === form.email_again.trim().toLowerCase();

export function checkForm(form: BuyerForm): FormErrors {
  const errors: FormErrors = {};
  for (const { name } of FIELDS) if (NEEDED[name] && !form[name].trim()) errors[name] = NEEDED[name];
  const wrong: Partial<Record<FormField, boolean>> = {
    email: !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email.trim()),
    email_again: !sameEmail(form),
    phone: !/^\+?\d{8,15}$/.test(phoneOf(form.phone)),
    state: !STATES.includes(form.state),
    pincode: !/^[1-9]\d{5}$/.test(form.pincode.trim()),
    gstin: form.gstin.trim() !== '' && !/^[0-9A-Z]{15}$/i.test(form.gstin.trim()),
  };
  for (const { name } of FIELDS) if (!errors[name] && wrong[name]) errors[name] = FIELD_PROBLEM[name];
  return errors;
}

export function formBody(form: BuyerForm) {
  const { email_again, ...rest } = form;
  return {
    ...Object.fromEntries(Object.entries(rest).map(([name, value]) => [name, value.trim()])),
    phone: phoneOf(form.phone),
    gstin: form.gstin.trim().toUpperCase() || null,
  };
}
