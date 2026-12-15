// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { DateRangeFilter, FilterSelect, ListToolbar, SortControl } from './ListControls';

afterEach(() => {
  cleanup();
});

const options = [
  { value: 'issue_date', label: 'Issue date' },
  { value: 'amount', label: 'Amount' },
];

describe('SortControl', () => {
  it('picking a key keeps the direction, the button flips it', () => {
    const onChange = vi.fn();
    render(<SortControl options={options} sort="issue_date" order="desc" onChange={onChange} />);
    fireEvent.change(screen.getByLabelText('Sort by'), { target: { value: 'amount' } });
    expect(onChange).toHaveBeenLastCalledWith('amount', 'desc');
    fireEvent.click(screen.getByRole('button', { name: /switch to ascending/i }));
    expect(onChange).toHaveBeenLastCalledWith('issue_date', 'asc');
  });

  it('says which way it sorts', () => {
    render(<SortControl options={options} sort="amount" order="asc" onChange={() => {}} />);
    expect(screen.getByRole('button', { name: /switch to descending/i })).toBeTruthy();
  });
});

describe('FilterSelect', () => {
  it('shows the all-choice for an empty value and reports a pick', () => {
    const onChange = vi.fn();
    render(<FilterSelect label="Status" value="" allLabel="All statuses" options={[{ value: 'paid', label: 'Paid' }]} onChange={onChange} />);
    expect((screen.getByLabelText('Status') as HTMLSelectElement).value).toBe('');
    fireEvent.change(screen.getByLabelText('Status'), { target: { value: 'paid' } });
    expect(onChange).toHaveBeenCalledWith('paid');
  });
});

describe('DateRangeFilter', () => {
  it('each end is its own input and the other end bounds it', () => {
    const onChange = vi.fn();
    render(<DateRangeFilter label="Issued" from="2026-10-02" to="2026-10-09" onChange={onChange} />);
    const from = screen.getByLabelText('Issued from') as HTMLInputElement;
    const to = screen.getByLabelText('Issued to') as HTMLInputElement;
    expect(from.max).toBe('2026-10-09');
    expect(to.min).toBe('2026-10-02');
    fireEvent.change(from, { target: { value: '2026-10-04' } });
    expect(onChange).toHaveBeenLastCalledWith({ from: '2026-10-04', to: '2026-10-09' });
  });
});

describe('ListToolbar', () => {
  it('shows Clear with the count only when something is active', () => {
    const onClear = vi.fn();
    const { rerender } = render(
      <ListToolbar active={0} onClear={onClear}>
        <span>controls</span>
      </ListToolbar>,
    );
    expect(screen.queryByText(/Clear/)).toBeNull();
    rerender(
      <ListToolbar active={3} onClear={onClear}>
        <span>controls</span>
      </ListToolbar>,
    );
    fireEvent.click(screen.getByText('Clear (3)'));
    expect(onClear).toHaveBeenCalledTimes(1);
  });
});
