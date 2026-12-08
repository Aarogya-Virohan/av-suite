/**
 * On-screen name of a signed-in person: "Dr. Asha Rao". Same rule as the
 * backend (services/person_name.py): a title already typed inside the first
 * name is not repeated.
 */
export function formatPersonName(prefix?: string | null, firstName?: string | null, lastName?: string | null): string {
  const first = (firstName ?? '').trim();
  const name = [first, (lastName ?? '').trim()].filter(Boolean).join(' ');
  const title = (prefix ?? '').trim();
  if (!title || !name) return name;
  const bare = (value: string) => value.replace(/\.+$/, '').toLowerCase();
  return bare(first.split(/\s+/)[0] ?? '') === bare(title) ? name : `${title} ${name}`;
}
