import type { Metadata } from 'next';
import { SignIn } from '../../../components/store/SignIn';
import { safeUrl } from '../../../lib/values';

export const metadata: Metadata = { title: 'Sign in' };

/** ?back=cart is the only way back there is. Any other value means the account page. */
export default async function LoginPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const toCart = (await searchParams).back === 'cart';
  return <main><SignIn toCart={toCart} crmUrl={safeUrl(process.env.NEXT_PUBLIC_CRM_APP_URL)} /></main>;
}
