import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { DataTable, type Column } from './DataTable';
import { cardTable } from './card-table';

type Row = { id: string; name: string };
const rows: Row[] = [{ id: '1', name: 'Asha' }];
const columns: Column<Row>[] = [{ key: 'name', header: 'Name' }];
const server = { currentPage: 1, pageSize: 10, onPageChange: () => {}, onSearchChange: () => {} };

/** jsdom has no layout: give the scroll area a width, a content width and a position. */
function layout(content: number, area: number) {
  vi.spyOn(HTMLElement.prototype, 'scrollWidth', 'get').mockReturnValue(content);
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(area);
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('DataTable count', () => {
  it('says 1 entry, and entries for any other number', () => {
    const { rerender } = render(<DataTable columns={columns} data={rows} {...server} totalItems={1} />);
    expect(screen.getByText('Showing 1 entry')).toBeTruthy();
    rerender(<DataTable columns={columns} data={rows} {...server} totalItems={0} />);
    expect(screen.getByText('Showing 0 entries')).toBeTruthy();
    rerender(<DataTable columns={columns} data={rows} {...server} totalItems={19} />);
    expect(screen.getByText('Showing 19 entries')).toBeTruthy();
  });
});

describe('DataTable search hint', () => {
  it('is drawn until something is typed, and the box keeps its placeholder', () => {
    render(<DataTable columns={columns} data={rows} searchField={(r) => r.name} searchPlaceholder="Search by name" />);
    const box = screen.getByPlaceholderText('Search by name');
    expect(screen.getByText('Search by name')).toBeTruthy();
    fireEvent.change(box, { target: { value: 'a' } });
    expect(screen.queryByText('Search by name')).toBeNull();
  });
});

describe('DataTable columns that do not fit', () => {
  it('says nothing when every column fits', () => {
    layout(400, 400);
    render(<DataTable columns={columns} data={rows} />);
    expect(screen.queryByText(/More columns/)).toBeNull();
  });

  it('says where the hidden columns are and scrolls to them', () => {
    layout(1000, 400);
    const scrollBy = vi.fn();
    HTMLElement.prototype.scrollBy = scrollBy as never;
    render(<DataTable columns={columns} data={rows} />);
    expect(screen.getByText('More columns on the right')).toBeTruthy();
    const left = screen.getByRole('button', { name: 'Show columns on the left' }) as HTMLButtonElement;
    const right = screen.getByRole('button', { name: 'Show columns on the right' }) as HTMLButtonElement;
    expect(left.disabled).toBe(true);
    fireEvent.click(right);
    expect(scrollBy).toHaveBeenCalledWith({ left: 320, behavior: 'smooth' });

    const area = screen.getByRole('table').parentElement as HTMLElement;
    area.scrollLeft = 600;
    fireEvent.scroll(area);
    expect(screen.getByText('More columns on the left')).toBeTruthy();
    expect(right.disabled).toBe(true);
    expect(left.disabled).toBe(false);
  });
});

describe('cardTable', () => {
  it('changes nothing from md up: every class is for phones only', () => {
    for (const classes of Object.values(cardTable)) {
      for (const name of classes.split(' ')) expect(name.startsWith('max-md:')).toBe(true);
    }
  });

  it('gives buttons and selects in a card 40 px', () => {
    expect(cardTable.value).toContain('max-md:[&_button]:min-h-10');
    expect(cardTable.value).toContain('max-md:[&_select]:min-h-10');
  });
});
