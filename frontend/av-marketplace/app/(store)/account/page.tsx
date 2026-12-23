import type { Metadata } from 'next';
import { cookies } from 'next/headers';
import { Account } from '../../../components/store/Account';
import { SESSION_COOKIE_NAME } from '../../../lib/server/session';
import { getTools } from '../../../lib/server/store-api';
import { safeUrl } from '../../../lib/values';

export const metadata: Metadata = { title: 'My account' };

export default async function AccountPage() {
  const [jar, tools] = await Promise.all([cookies(), getTools()]);
  return <main><Account hasSession={jar.has(SESSION_COOKIE_NAME)} store={tools} crmUrl={safeUrl(process.env.NEXT_PUBLIC_CRM_APP_URL)} /></main>;
}
