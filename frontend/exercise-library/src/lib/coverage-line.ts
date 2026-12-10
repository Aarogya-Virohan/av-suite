import type { CategoryGroup } from './api';

const numbers = new Intl.NumberFormat('en-IN');

/**
 * The line under a filter group header that says how much of the library
 * carries this group's tags, for example "Tagged for 1,656 of 2,797
 * exercises". Shown only while a group is partly tagged: picking a value in
 * such a group leaves out the exercises that have no value in it. Returns
 * null when the group is fully tagged, when there is nothing to count, or
 * when the server sent no coverage numbers.
 */
export function coverageLine(group: Pick<CategoryGroup, 'tagged' | 'total'>): string | null {
  const { tagged, total } = group;
  if (typeof tagged !== 'number' || typeof total !== 'number') return null;
  if (!Number.isFinite(tagged) || !Number.isFinite(total)) return null;
  if (total <= 0 || tagged >= total) return null;
  return `Tagged for ${numbers.format(Math.max(0, tagged))} of ${numbers.format(total)} exercises`;
}
