'use client';

/**
 * "← CRM" in the top bar of every tool (D4). Same file in exercise-library,
 * posture-tool and psychosocial; keep the copies identical.
 * Hidden when this build has no CRM address.
 */
import { useSyncExternalStore } from 'react';
import { toolUrl } from '@/lib/hub';
import { forgetReturnTarget, resolveReturnTarget } from '@/lib/return-target';

const BASE =
  'inline-flex h-9 shrink-0 items-center gap-1.5 rounded-lg border px-3 text-sm font-semibold transition-colors focus:outline-none focus-visible:ring-2';
const TONES = {
  onLight: 'border-[#C9C2AE] bg-transparent text-[#141A33] hover:bg-black/5 focus-visible:ring-[#4E888F]',
  onDark: 'border-white/40 bg-transparent text-white hover:bg-white/10 focus-visible:ring-[#C1FF72]',
} as const;

const noSubscribe = () => () => {};

export function BackToCrm({ tone = 'onLight', className = '' }: { tone?: keyof typeof TONES; className?: string }) {
  const crmUrl = toolUrl('crm');
  // Server and first paint use the CRM home; the browser then switches to the kept return target.
  const href = useSyncExternalStore(
    noSubscribe,
    () => resolveReturnTarget() ?? crmUrl,
    () => crmUrl,
  );

  if (!crmUrl || !href) return null;
  return (
    <a
      href={href}
      onClick={forgetReturnTarget}
      data-testid="back-to-crm"
      title="Back to CRM"
      aria-label="Back to CRM"
      className={`${BASE} ${TONES[tone]} ${className}`.trim()}
    >
      <svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true">
        <path d="M13 8H3m0 0 4-4M3 8l4 4" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <span>CRM</span>
    </a>
  );
}
