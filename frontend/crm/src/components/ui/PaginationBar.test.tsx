import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { PaginationBar } from './PaginationBar';

describe('PaginationBar', () => {
  afterEach(() => {
    cleanup();
  });

  it('shows the range and the total from the server', () => {
    render(<PaginationBar page={2} pageSize={25} total={312} onPageChange={() => {}} />);
    expect(screen.getByText('Showing 26-50 of 312')).toBeTruthy();
    expect(screen.getByText('Page 2 of 13')).toBeTruthy();
  });

  it('the last page ends at the total and next is disabled', () => {
    render(<PaginationBar page={13} pageSize={25} total={312} onPageChange={() => {}} />);
    expect(screen.getByText('Showing 301-312 of 312')).toBeTruthy();
    expect((screen.getByLabelText('Next page') as HTMLButtonElement).disabled).toBe(true);
  });

  it('first page disables previous; an empty list shows 0-0 of 0', () => {
    const { rerender } = render(<PaginationBar page={1} pageSize={10} total={40} onPageChange={() => {}} />);
    expect((screen.getByLabelText('Previous page') as HTMLButtonElement).disabled).toBe(true);
    rerender(<PaginationBar page={1} pageSize={10} total={0} onPageChange={() => {}} />);
    expect(screen.getByText('Showing 0-0 of 0')).toBeTruthy();
    expect(screen.getByText('Page 1 of 1')).toBeTruthy();
  });

  it('calls back with the next and previous page and the chosen page size', () => {
    const onPage = vi.fn();
    const onSize = vi.fn();
    render(<PaginationBar page={2} pageSize={10} total={100} onPageChange={onPage} onPageSizeChange={onSize} />);
    fireEvent.click(screen.getByLabelText('Next page'));
    fireEvent.click(screen.getByLabelText('Previous page'));
    expect(onPage.mock.calls).toEqual([[3], [1]]);
    fireEvent.change(screen.getByRole('combobox'), { target: { value: '50' } });
    expect(onSize).toHaveBeenCalledWith(50);
  });
});
