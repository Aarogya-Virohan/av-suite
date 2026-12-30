import React from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { type AccessItem, type AccessOptions, patientsHint } from './access';
import { type CreatedUser, addedMessage } from './api';
import { AccessFields } from './components/AccessFields';
import { toolHint } from './tools';

const item = (key: string, state: AccessItem['state'], available = true): AccessItem => ({
  key, label: key, description: '', state, available, standard: false,
});
const options = (patients: AccessItem['state']): AccessOptions => ({
  role: 'therapist',
  areas: [item('patients', patients), item('appointments', 'on'), item('billing', 'off'), item('clinical', 'off'), item('leads', 'on')],
  additional: [],
});
const context = { role: 'therapist', tools: [], toolsBefore: [] };
afterEach(cleanup);

describe('areas that need Patients (LIVE-D20)', () => {
  it('shows a hint, blocks nothing and changes nothing else', () => {
    const onChange = vi.fn();
    render(<AccessFields options={options('off')} changes={{ billing: true }} onChange={onChange} context={context} />);
    expect(screen.getByTestId('needs-patients-appointments').textContent).toContain('Needs Patients');
    expect(screen.getByTestId('needs-patients-billing')).toBeTruthy();
    expect(screen.queryByTestId('needs-patients-clinical')).toBeNull();
    expect(screen.queryByTestId('needs-patients-leads')).toBeNull();
    fireEvent.click(document.getElementById('access-clinical')!);
    expect(onChange).toHaveBeenCalledWith({ billing: true, clinical: true });
  });

  it('goes away with Patients on or partly on, and comes back when it is switched off', () => {
    const visit = item('appointments', 'on');
    expect(patientsHint(visit, options('on'), {}, context)).toBeNull();
    expect(patientsHint(visit, options('partial'), {}, context)).toBeNull();
    expect(patientsHint(visit, options('off'), { patients: true }, context)).toBeNull();
    expect(patientsHint(visit, options('on'), { patients: false }, context)).toContain('Needs Patients');
    // Clinical records cannot be on for front desk, so there is nothing to say.
    expect(patientsHint(item('clinical', 'on', false), options('off'), {}, context)).toBeNull();
  });
});

describe('words', () => {
  it('the Screening tool does not promise the answers', () => {
    for (const role of ['admin', 'therapist']) {
      expect(toolHint('psycho-social-screening', role)).toContain('only while "See screening answers" is on');
      expect(toolHint('psycho-social-screening', role)).not.toMatch(/see results|not included/);
    }
  });

  it('tells the admin when an earlier account came back (BT-C1)', () => {
    const back = { first_name: 'Ravi', last_name: 'Kumar', returned: true } as CreatedUser;
    expect(addedMessage(back, 'ravi kumar')).toMatchObject({ stay: false });
    expect(addedMessage(back, 'ravi kumar').text).toContain('Ravi Kumar is back');
    expect(addedMessage(back, 'Asha Rao')).toMatchObject({ stay: true });
    expect(addedMessage(back, 'Asha Rao').text).toContain('belonged to Ravi Kumar');
    // An older server sends no flag.
    expect(addedMessage({ first_name: 'A', last_name: 'B' } as CreatedUser, 'A B')).toEqual({ text: 'A B added', stay: false });
  });
});
