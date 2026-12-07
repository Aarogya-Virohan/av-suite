'use client';

import React, { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { ChevronUp, KeyRound } from 'lucide-react';
import { Avatar } from '@/components/ui/brand';
import { cn } from '@/lib/cn';
import { OPERATOR_ROLE_LABEL } from '@/lib/format';
import { CHANGE_PASSWORD_PATH, useSession } from '@/store/session';

/**
 * Name card at the bottom of the sidebar. It opens a small account menu with
 * "Change password". Closes on Escape, on a click outside and after a choice.
 */
export function AccountMenu({ onNavigate }: { onNavigate?: () => void }) {
  const operator = useSession((s) => s.operator);
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onPointer = (event: MouseEvent) => {
      if (root.current && !root.current.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onPointer);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onPointer);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  return (
    <div ref={root} className="relative min-w-0 flex-1">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label="Account menu"
        className="flex w-full cursor-pointer items-center gap-3 rounded-lg text-left transition-colors hover:bg-white/[0.06]"
      >
        <Avatar name={operator?.name} size={34} />
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-semibold">{operator?.name}</span>
          <span className="block truncate text-[11px] text-[#aab2d6]">{operator ? OPERATOR_ROLE_LABEL[operator.role] : ''} · Super admin</span>
        </span>
        <ChevronUp className={cn('h-4 w-4 shrink-0 text-[#aab2d6] transition-transform', !open && 'rotate-180')} />
      </button>
      {open && (
        <div
          role="menu"
          aria-label="Account"
          className="absolute bottom-full left-0 z-40 mb-2 w-52 overflow-hidden rounded-xl border border-line bg-card py-1 text-ink shadow-card"
        >
          <Link
            href={CHANGE_PASSWORD_PATH}
            role="menuitem"
            onClick={() => {
              setOpen(false);
              onNavigate?.();
            }}
            className="flex items-center gap-2.5 whitespace-nowrap px-3.5 py-2.5 text-sm font-medium text-ink-2 transition-colors hover:bg-slate-50 hover:text-ink"
          >
            <KeyRound className="h-4 w-4" strokeWidth={1.8} />
            <span>Change password</span>
          </Link>
        </div>
      )}
    </div>
  );
}
