'use client';

import { useRouter } from 'next/navigation';
import { useEffect } from 'react';
import { Loader2 } from 'lucide-react';
import { useMe } from '@/components/staff/session-context';
import { homePath } from '@/lib/nav';

/** "/" opens the first menu item this user can see (Patients for almost everyone). */
export default function Home() {
  const router = useRouter();
  const target = homePath(useMe().capabilities);
  useEffect(() => {
    router.replace(target);
  }, [router, target]);
  return (
    <div className="flex justify-center py-20">
      <Loader2 className="h-6 w-6 animate-spin text-grove" aria-label="Loading" />
    </div>
  );
}
