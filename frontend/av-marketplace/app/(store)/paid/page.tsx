import type { Metadata } from 'next';
import { Paid } from '../../../components/store/Paid';
import { safeUrl } from '../../../lib/values';

export const metadata: Metadata = { title: 'Your order', robots: { index: false, follow: false } };

export default function PaidPage() {
  return <main><Paid crmUrl={safeUrl(process.env.NEXT_PUBLIC_CRM_APP_URL)} /></main>;
}
