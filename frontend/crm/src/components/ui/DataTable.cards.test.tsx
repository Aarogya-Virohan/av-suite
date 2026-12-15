import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { DataTable, type Column } from './DataTable';

afterEach(() => cleanup());

type Row = { id: string; name: string; email: string };
const rows: Row[] = [
  { id: '1', name: 'Asha', email: 'asha@example.com' },
  { id: '2', name: 'Bina', email: 'bina@example.com' },
];

describe('DataTable as cards on a phone (same markup, restyled below md)', () => {
  it('every cell carries its column header as a label; a column with no header has none', () => {
    const columns: Column<Row>[] = [
      { key: 'name', header: 'Name' },
      { key: 'email', header: 'Email' },
      { key: 'actions', header: '', render: () => <button type="button">Open</button> },
    ];
    render(<DataTable columns={columns} data={rows} />);
    const first = screen.getAllByRole('row')[1];
    const cells = within(first).getAllByRole('cell');
    expect(cells.map((c) => c.getAttribute('data-label'))).toEqual(['Name', 'Email', null]);
    expect(cells[0].textContent).toBe('Asha');
    expect(cells[2].textContent).toBe('Open');
  });

  it('writes the table roles out, because block display drops them, and draws each row once', () => {
    const columns: Column<Row>[] = [{ key: 'name', header: 'Name' }];
    render(<DataTable columns={columns} data={rows} />);
    expect(screen.getByRole('table')).toBeTruthy();
    expect(screen.getAllByRole('rowgroup')).toHaveLength(2);
    expect(screen.getAllByRole('columnheader')).toHaveLength(1);
    expect(screen.getAllByRole('row')).toHaveLength(1 + rows.length);
    expect(screen.getAllByText('Asha')).toHaveLength(1);
  });

  it('a tap on the row opens it; a tap on a button inside the row does only the button', () => {
    const onRow = vi.fn();
    const onButton = vi.fn();
    const columns: Column<Row>[] = [
      { key: 'name', header: 'Name' },
      {
        key: 'actions',
        header: '',
        render: () => (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onButton();
            }}
          >
            Act
          </button>
        ),
      },
    ];
    render(<DataTable columns={columns} data={rows} onRowClick={onRow} />);
    fireEvent.click(screen.getAllByText('Asha')[0]);
    expect(onRow).toHaveBeenCalledTimes(1);
    expect(onRow).toHaveBeenLastCalledWith(rows[0]);
    fireEvent.click(screen.getAllByRole('button', { name: 'Act' })[1]);
    expect(onButton).toHaveBeenCalledTimes(1);
    expect(onRow).toHaveBeenCalledTimes(1);
  });

  it('the loading and empty rows are one full-width cell', () => {
    const columns: Column<Row>[] = [
      { key: 'name', header: 'Name' },
      { key: 'email', header: 'Email' },
    ];
    const { rerender } = render(<DataTable columns={columns} data={[]} isLoading />);
    const loading = screen.getByText('Loading records...').closest('td') as HTMLElement;
    expect(loading.getAttribute('colspan')).toBe('2');
    expect(loading.getAttribute('data-label')).toBeNull();
    rerender(<DataTable columns={columns} data={[]} emptyMessage="No fee items yet." />);
    const empty = screen.getByText('No fee items yet.') as HTMLElement;
    expect(empty.getAttribute('colspan')).toBe('2');
    expect(empty.getAttribute('data-label')).toBeNull();
  });

  it('the footer select and arrows are 40 px on a phone', () => {
    const columns: Column<Row>[] = [{ key: 'name', header: 'Name' }];
    render(<DataTable columns={columns} data={rows} />);
    expect(screen.getByRole('combobox').className).toContain('h-10');
    expect(screen.getByRole('button', { name: 'Previous page' }).className).toContain('h-10 w-10');
    expect(screen.getByRole('button', { name: 'Next page' }).className).toContain('h-10 w-10');
  });
});
