import { MessageCircle } from 'lucide-react';
import { NO_SUPPORT_NUMBER_TEXT, requestAccessLink } from '../lib/support';

/** Request access through AV support. No support number set: a calm note, no button. */
export function RequestAccess({ what, clinicName, dark = false }: { what: string; clinicName?: string | null; dark?: boolean }) {
  const href = requestAccessLink(what, clinicName);
  if (!href) {
    return <p className={`text-xs font-medium ${dark ? 'text-[#c3c9e6]' : 'text-muted'}`}>{NO_SUPPORT_NUMBER_TEXT}</p>;
  }
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className={`inline-flex h-10 items-center justify-center gap-2 rounded-full px-4 text-sm font-semibold ${
        dark ? 'bg-lime text-midnight hover:bg-white' : 'btn-primary'
      }`}
    >
      <MessageCircle className="h-4 w-4" />
      Request access
    </a>
  );
}
