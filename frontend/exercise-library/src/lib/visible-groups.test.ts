import { describe, expect, it } from 'vitest';
import type { CategoryGroup } from './api';
import { visibleFilterGroups } from './visible-groups';

const v = (id: string, count: number, parent_id?: string) => ({ id, name: id.toUpperCase(), count, ...(parent_id ? { parent_id } : {}) });

const groups = (): CategoryGroup[] => [
  { key: 'domain', label: 'Domain', values: [v('d1', 5), v('d2', 3)] },
  { key: 'category', label: 'Category', values: [v('c1', 4, 'd1'), v('c2', 0, 'd1'), v('c3', 2, 'd2')] },
  { key: 'joint_region', label: 'Joint/Region', values: [v('knee', 7), v('shoulder_girdle', 0)] },
  { key: 'position', label: 'Position', values: [v('supine', 0), v('prone', 0)] },
];

const keys = (gs: CategoryGroup[]) => gs.map((g) => g.key);
const ids = (gs: CategoryGroup[], key: string) => gs.find((g) => g.key === key)?.values.map((x) => x.id);

describe('visibleFilterGroups', () => {
  it('hides a value with count 0', () => {
    const out = visibleFilterGroups(groups(), []);
    expect(ids(out, 'joint_region')).toEqual(['knee']);
    expect(ids(out, 'category')).toEqual(['c1', 'c3']);
  });

  it('keeps a selected value even when its count is 0', () => {
    const out = visibleFilterGroups(groups(), ['shoulder_girdle']);
    expect(ids(out, 'joint_region')).toEqual(['knee', 'shoulder_girdle']);
  });

  it('hides a group whose values are all 0', () => {
    expect(keys(visibleFilterGroups(groups(), []))).toEqual(['domain', 'category', 'joint_region']);
  });

  it('keeps a group with all 0 values when one of them is selected', () => {
    const out = visibleFilterGroups(groups(), ['prone']);
    expect(ids(out, 'position')).toEqual(['prone']);
  });

  it('brings a group back by itself once one value gets a count', () => {
    const input = groups();
    input[3] = { ...input[3], values: [v('supine', 1), v('prone', 0)] };
    const out = visibleFilterGroups(input, []);
    expect(keys(out)).toContain('position');
    expect(ids(out, 'position')).toEqual(['supine']);
  });

  it('applies domain narrowing first, then hiding', () => {
    const out = visibleFilterGroups(groups(), ['d1']);
    // c2 is in d1 but has 0; c3 has data but is in d2.
    expect(ids(out, 'category')).toEqual(['c1']);
    expect(out.find((g) => g.key === 'category')?.label).toBe('Category (in picked domain)');
  });

  it('keeps today\'s domain narrowing label and selected-outside-domain rule', () => {
    const out = visibleFilterGroups(groups(), ['d1', 'd2', 'c3']);
    expect(out.find((g) => g.key === 'category')?.label).toBe('Category (in picked domains)');
    expect(ids(out, 'category')).toEqual(['c1', 'c3']);
    const one = visibleFilterGroups(groups(), ['d1', 'c3']);
    expect(ids(one, 'category')).toEqual(['c1', 'c3']);
  });

  it('hides the category group when the picked domain has no values with data', () => {
    const input = groups();
    input[1] = { ...input[1], values: [v('c1', 0, 'd1'), v('c3', 2, 'd2')] };
    expect(keys(visibleFilterGroups(input, ['d1']))).not.toContain('category');
  });

  it('"Show all" count equals the visible values only', () => {
    const input = groups();
    input[2] = {
      ...input[2],
      values: Array.from({ length: 10 }, (_, i) => v(`j${i}`, i % 2)),
    };
    const jr = visibleFilterGroups(input, []).find((g) => g.key === 'joint_region');
    // GroupBox shows "Show all {values.length}" from what it receives.
    expect(jr?.values.length).toBe(5);
  });

  it('does not change counts', () => {
    const out = visibleFilterGroups(groups(), []);
    expect(out.find((g) => g.key === 'joint_region')?.values[0].count).toBe(7);
  });

  it('returns an empty list when nothing has data', () => {
    const input: CategoryGroup[] = [{ key: 'position', label: 'Position', values: [v('a', 0)] }];
    expect(visibleFilterGroups(input, [])).toEqual([]);
  });

  it('does not mutate the input', () => {
    const input = groups();
    const before = JSON.parse(JSON.stringify(input));
    visibleFilterGroups(input, ['d1', 'shoulder_girdle']);
    visibleFilterGroups(input, []);
    expect(input).toEqual(before);
  });
});
