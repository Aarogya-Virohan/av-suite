import type { Metadata } from 'next';
import { SignIn } from '../../../components/store/SignIn';
import { safeUrl } from '../../../lib/values';

export const metadata: Metadata = { title: 'Sign in' };

export default function LoginPage() {
  return <main><SignIn crmUrl={safeUrl(process.env.NEXT_PUBLIC_CRM_APP_URL)} /></main>;
}
