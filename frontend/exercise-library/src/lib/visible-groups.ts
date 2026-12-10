import type { CategoryGroup } from './api';

/**
 * Groups and values the filter panel shows (decision D5: what has no data
 * is hidden). Only for the filter panel; the category edit dialog keeps
 * every group and value.
 *
 * 1. Category values follow the picked domains (EL-D-012), as before: with
 *    no domain picked every value stays; a ticked category always stays.
 * 2. A value with count 0 is hidden, unless it is ticked (so it can be
 *    cleared).
 * 3. A group left with no values is hidden.
 * Counts are passed through untouched, and the input is never changed. When
 * data arrives for a group its values show again by themselves.
 */
export function visibleFilterGroups(groups: CategoryGroup[], selected: string[]): CategoryGroup[] {
  const ticked = new Set(selected);
  const domains = groups.find((g) => g.key === 'domain');
  const picked = new Set(domains ? domains.values.filter((v) => ticked.has(v.id)).map((v) => v.id) : []);

  const out: CategoryGroup[] = [];
  for (const g of groups) {
    let label = g.label;
    let values = g.values;
    if (g.key === 'category' && picked.size > 0) {
      label = `${g.label} (in picked domain${picked.size > 1 ? 's' : ''})`;
      values = values.filter((v) => (v.parent_id && picked.has(v.parent_id)) || ticked.has(v.id));
    }
    values = values.filter((v) => v.count > 0 || ticked.has(v.id));
    if (values.length === 0) continue;
    out.push({ ...g, label, values });
  }
  return out;
}
