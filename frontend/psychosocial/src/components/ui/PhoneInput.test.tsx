// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import React from 'react';
import { PhoneInput } from './PhoneInput';

function Harness({ initial = '' }: { initial?: string }) {
  const [value, setValue] = React.useState(initial);
  return (
    <div>
      <PhoneInput id="p" value={value} onChange={setValue} />
      <output data-testid="value">{value}</output>
    </div>
  );
}

const box = () => screen.getByRole('textbox') as HTMLInputElement;
const stored = () => screen.getByTestId('value').textContent;

describe('PhoneInput', () => {
  afterEach(cleanup);

  it('starts on +91 and shows no check mark for an empty field', () => {
    render(<Harness />);
    expect((screen.getByLabelText('Country code') as HTMLSelectElement).value).toBe('IN');
    expect(screen.queryByTestId('phone-valid')).toBeNull();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('shows the check mark as soon as the number is valid and stores E.164', () => {
    render(<Harness />);
    fireEvent.change(box(), { target: { value: '98765' } });
    expect(screen.queryByTestId('phone-valid')).toBeNull();
    fireEvent.change(box(), { target: { value: '98765 43210' } });
    expect(screen.getByTestId('phone-valid')).toBeTruthy();
    expect(screen.getByLabelText('Valid phone number')).toBeTruthy();
    expect(stored()).toBe('+919876543210');
    // What was typed is not rewritten under the cursor.
    expect(box().value).toBe('98765 43210');
  });

  it('does not nag while typing, then says it calmly after the field is left', () => {
    render(<Harness />);
    fireEvent.change(box(), { target: { value: '12345' } });
    expect(screen.queryByRole('alert')).toBeNull();
    fireEvent.blur(box());
    expect(screen.getByRole('alert').textContent).toBe('Please enter a valid phone number.');
    expect(box().getAttribute('aria-invalid')).toBe('true');
    fireEvent.change(box(), { target: { value: '9876543210' } });
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('accepts a number with a 0 in front', () => {
    render(<Harness />);
    fireEvent.change(box(), { target: { value: '09876543210' } });
    expect(screen.getByTestId('phone-valid')).toBeTruthy();
    expect(stored()).toBe('+919876543210');
  });

  it('switches the country when a number is pasted with its code', () => {
    render(<Harness />);
    fireEvent.change(box(), { target: { value: '+44 20 7183 8750' } });
    expect((screen.getByLabelText('Country code') as HTMLSelectElement).value).toBe('GB');
    expect(box().value).toBe('2071838750');
    expect(stored()).toBe('+442071838750');
    expect(screen.getByTestId('phone-valid')).toBeTruthy();
  });

  it('uses the chosen country for the digits typed', () => {
    render(<Harness />);
    fireEvent.change(screen.getByLabelText('Country code'), { target: { value: 'US' } });
    fireEvent.change(box(), { target: { value: '415 555 2671' } });
    expect(stored()).toBe('+14155552671');
    expect(screen.getByTestId('phone-valid')).toBeTruthy();
  });

  it('shows a stored number split into country and digits, with the check mark', () => {
    render(<Harness initial="+919876543210" />);
    expect(box().value).toBe('9876543210');
    expect((screen.getByLabelText('Country code') as HTMLSelectElement).value).toBe('IN');
    expect(screen.getByTestId('phone-valid')).toBeTruthy();
  });

  it('shows the message the form gives it', () => {
    render(<PhoneInput id="p" value="" onChange={() => {}} errorMessage="Please enter a valid phone number." />);
    expect(screen.getByRole('alert').textContent).toBe('Please enter a valid phone number.');
  });
});
