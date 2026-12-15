import { describe, expect, it } from 'vitest';
import {
  activeCount,
  apiParams,
  applyPatch,
  defaultListState,
  orderForSort,
  parseListState,
  writeListState,
  type ListStateConfig,
} from './list-state';

const cfg: ListStateConfig = {
  prefix: 'inv',
  sorts: ['issue_date', 'amount', 'patient', 'status'],
  defaultSort: 'issue_date',
  defaultOrder: 'desc',
  orderFor: { amount: 'desc', patient: 'asc', status: 'asc' },
  filters: { status: ['paid', 'unpaid'], start_date: null, patient_id: null },
  pageSizes: [10, 25, 50],
};

describe('parseListState', () => {
  it('a bare URL is the default list', () => {
    expect(parseListState('', cfg)).toEqual(defaultListState(cfg));
    expect(defaultListState(cfg)).toMatchObject({ sort: 'issue_date', order: 'desc', page: 1, size: 10, q: '' });
  });

  it('reads sort, order, page, size, search and filters', () => {
    const s = parseListState('inv_sort=amount&inv_order=asc&inv_page=3&inv_size=25&inv_q=neha&inv_status=paid&inv_start_date=2026-10-04', cfg);
    expect(s).toMatchObject({ sort: 'amount', order: 'asc', page: 3, size: 25, q: 'neha' });
    expect(s.filters).toEqual({ status: 'paid', start_date: '2026-10-04' });
  });

  it('a sort key picked without a direction starts with its natural direction', () => {
    expect(parseListState('inv_sort=amount', cfg).order).toBe('desc');
    expect(parseListState('inv_sort=patient', cfg).order).toBe('asc');
  });

  it('ignores anything off the allowlist', () => {
    const s = parseListState(
      'inv_sort=total_amount;drop&inv_order=sideways&inv_page=-4&inv_size=9999&inv_status=hacked&inv_start_date=yesterday&inv_patient_id=not an id&other=1',
      cfg,
    );
    expect(s).toEqual(defaultListState(cfg));
  });

  it('a prefix keeps two lists on one page apart', () => {
    const pay: ListStateConfig = { ...cfg, prefix: 'pay', sorts: ['amount'], defaultSort: 'amount' };
    const url = 'inv_sort=patient&pay_sort=amount&pay_page=2';
    expect(parseListState(url, cfg).sort).toBe('patient');
    expect(parseListState(url, pay)).toMatchObject({ sort: 'amount', page: 2 });
  });
});

describe('writeListState', () => {
  it('writes only what differs from the defaults', () => {
    expect(writeListState(new URLSearchParams(), defaultListState(cfg), cfg).toString()).toBe('');
    const s = { ...defaultListState(cfg), sort: 'amount', order: 'desc' as const, page: 2, filters: { status: 'paid' } };
    expect(writeListState(new URLSearchParams(), s, cfg).toString()).toBe('inv_sort=amount&inv_page=2&inv_status=paid');
    const flipped = { ...s, order: 'asc' as const };
    expect(writeListState(new URLSearchParams(), flipped, cfg).toString()).toContain('inv_order=asc');
  });

  it('keeps params that belong to other things on the page', () => {
    const out = writeListState(new URLSearchParams('tab=payments&inv_page=5'), defaultListState(cfg), cfg);
    expect(out.toString()).toBe('tab=payments');
  });

  it('round trips', () => {
    const s = { ...defaultListState(cfg), q: 'a b', sort: 'status', order: 'desc' as const, page: 4, size: 50, filters: { status: 'unpaid', start_date: '2026-01-02' } };
    expect(parseListState(writeListState(new URLSearchParams(), s, cfg), cfg)).toEqual(s);
  });
});

describe('applyPatch', () => {
  const base = { ...defaultListState(cfg), page: 4 };

  it('a page change alone keeps the other state', () => {
    expect(applyPatch(base, { page: 5 }).page).toBe(5);
  });

  it('a new sort, filter, search or size goes back to page 1', () => {
    expect(applyPatch(base, { sort: 'amount' }).page).toBe(1);
    expect(applyPatch(base, { filters: { status: 'paid' } }).page).toBe(1);
    expect(applyPatch(base, { q: 'x' }).page).toBe(1);
    expect(applyPatch(base, { size: 25 }).page).toBe(1);
  });

  it('setting the same value again does not reset the page (the table re-sends its search on mount)', () => {
    expect(applyPatch(base, { q: '' }).page).toBe(4);
    expect(applyPatch(base, { sort: 'issue_date', order: 'desc' }).page).toBe(4);
  });

  it('an empty filter value removes the filter', () => {
    const withFilter = applyPatch(base, { filters: { status: 'paid' } });
    expect(applyPatch(withFilter, { filters: { status: '' } }).filters).toEqual({});
  });
});

describe('apiParams and activeCount', () => {
  it('always sends sort and order, search trimmed, filters as given', () => {
    const s = { ...defaultListState(cfg), q: ' neha ', filters: { status: 'paid' } };
    expect(apiParams(s, cfg, { patient_id: 'p1', empty: undefined })).toEqual({
      sort: 'issue_date', order: 'desc', search: 'neha', status: 'paid', patient_id: 'p1',
    });
  });

  it('counts what the Clear button would undo', () => {
    expect(activeCount(defaultListState(cfg), cfg)).toBe(0);
    const s = { ...defaultListState(cfg), q: 'x', sort: 'amount', order: 'asc' as const, filters: { status: 'paid', start_date: '2026-01-01' } };
    expect(activeCount(s, cfg)).toBe(4);
    expect(orderForSort(cfg, 'amount')).toBe('desc');
  });
});
