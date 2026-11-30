import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { DataTable, type Column } from './DataTable';

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

type Row = { id: string; name: string; amount: number };
const rows: Row[] = [
  { id: '1', name: 'Asha', amount: 100 },
  { id: '2', name: 'Bina', amount: 300 },
];
const columns: Column<Row>[] = [
  { key: 'name', header: 'Name', sortKey: 'name' },
  { key: 'amount', header: 'Amount', sortKey: 'amount' },
  { key: 'note', header: 'Note', render: () => '-' },
];
const server = { totalItems: 2, currentPage: 1, pageSize: 10, onPageChange: () => {} };

describe('DataTable sorting', () => {
  it('a sortable header is a button that asks for its key and marks the active column', () => {
    const onSort = vi.fn();
    render(<DataTable columns={columns} data={rows} {...server} sort={{ key: 'amount', order: 'desc' }} onSortChange={onSort} />);
    fireEvent.click(screen.getByRole('button', { name: 'Name' }));
    expect(onSort).toHaveBeenCalledWith('name');
    const active = screen.getByRole('columnheader', { name: /Amount/ });
    expect(active.getAttribute('aria-sort')).toBe('descending');
    expect(screen.getByRole('columnheader', { name: /Name/ }).getAttribute('aria-sort')).toBeNull();
  });

  it('a column without a sort key stays plain text', () => {
    render(<DataTable columns={columns} data={rows} {...server} sort={{ key: 'name', order: 'asc' }} onSortChange={() => {}} />);
    expect(screen.queryByRole('button', { name: 'Note' })).toBeNull();
    expect(screen.getByRole('columnheader', { name: /Name/ }).getAttribute('aria-sort')).toBe('ascending');
  });

  it('without server paging the headers are not sortable (the page owns sorting)', () => {
    render(<DataTable columns={columns} data={rows} onSortChange={() => {}} />);
    expect(screen.queryByRole('button', { name: 'Name' })).toBeNull();
  });
});

describe('DataTable search value', () => {
  it('shows the search from the URL and follows a Clear', () => {
    const { rerender } = render(<DataTable columns={columns} data={rows} {...server} onSearchChange={() => {}} searchValue="neha" />);
    expect((screen.getByPlaceholderText('Search...') as HTMLInputElement).value).toBe('neha');
    rerender(<DataTable columns={columns} data={rows} {...server} onSearchChange={() => {}} searchValue="" />);
    expect((screen.getByPlaceholderText('Search...') as HTMLInputElement).value).toBe('');
  });

  it('what the user typed is not overwritten by its own echo from the URL', () => {
    vi.useFakeTimers();
    const onSearch = vi.fn();
    const { rerender } = render(<DataTable columns={columns} data={rows} {...server} onSearchChange={onSearch} searchValue="" />);
    const box = screen.getByPlaceholderText('Search...') as HTMLInputElement;
    fireEvent.change(box, { target: { value: 'ab' } });
    act(() => {
      vi.advanceTimersByTime(450);
    });
    expect(onSearch).toHaveBeenLastCalledWith('ab');
    fireEvent.change(box, { target: { value: 'abc' } }); // typed before the URL caught up
    rerender(<DataTable columns={columns} data={rows} {...server} onSearchChange={onSearch} searchValue="ab" />);
    expect(box.value).toBe('abc');
  });
});
