import React from 'react';
import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

vi.mock('../../patients/api', () => ({
  usePatient: () => ({ data: { id: 'p1', first_name: 'Jane', last_name: 'Doe', phone: '+919876543210', display_number: 3 } }),
  usePatientCaseId: () => (n: number) => `ADP-00000${n}`,
}));
vi.mock('../../settings/api', () => ({
  useClinicSettings: () => ({ data: { name: 'Grove Physio', phone: '+911204567890', email: 'hi@grove.in' } }),
}));
vi.mock('../api', () => ({
  downloadInvoicePdf: vi.fn(),
  useInvoicePayments: () => ({ data: [], isLoading: false }),
}));

import { InvoicePreviewModal } from './InvoicePreviewModal';

const invoice = {
  id: 'i1', invoice_number: 'INV-1', patient_id: 'p1', patient_name: 'Jane Doe', status: 'unpaid',
  items: [], subtotal: '0', total: '0', amount_paid: '0', balance: '0', issue_date: '2026-12-14', created_at: '2026-12-14T10:00:00Z',
};

describe('invoice preview phones', () => {
  it('shows patient and clinic phones readable, never raw E.164', () => {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    render(<InvoicePreviewModal isOpen onClose={() => {}} invoice={invoice as any} />);
    expect(screen.getByText('+91 98765 43210')).toBeTruthy();
    expect(screen.getByText(/\+91 120 456 7890/)).toBeTruthy();
    expect(document.body.textContent).not.toContain('+919876543210');
    expect(document.body.textContent).not.toContain('+911204567890');
  });
});
