/** Role names as the CRM shows them. Same file in the three tool apps. */
const LABELS: Record<string, string> = {
  admin: 'Admin',
  therapist: 'Therapist',
  front_desk: 'Front Desk',
};

export function roleLabel(role: string | null | undefined): string {
  if (!role) return 'Member';
  return LABELS[role] ?? role.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}
