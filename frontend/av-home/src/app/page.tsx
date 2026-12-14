'use client';

import Link from 'next/link';
import { ArrowUpRight, Store } from 'lucide-react';
import { CenterNote, Loading, Paused, Shell } from '../components/Shell';
import { Updates } from '../components/Updates';
import { useHome } from '../components/useHome';
import { TILE_CLASS, TOOL_ICON } from '../components/icons';
import { toolUrl } from '../lib/hub';
import { launcherTools } from '../lib/products';

export default function LauncherPage() {
  const { state, reload } = useHome();

  if (state.kind === 'loading') return <Loading text="Loading your tools..." />;
  if (state.kind === 'paused') return <Paused />;
  if (state.kind === 'error') {
    return (
      <CenterNote
        title="Could not load your tools"
        text={state.message}
        action={
          <button type="button" onClick={reload} className="btn-primary h-10 cursor-pointer rounded-full px-5 text-sm font-semibold">
            Try again
          </button>
        }
      />
    );
  }

  const { ctx, installed } = state.data;
  const clinicName = ctx.active_workspace?.name ?? null;
  const firstName = ctx.user.name.split(' ')[0] || null;
  const crm = toolUrl('crm');

  if (ctx.user.must_change_password) {
    return (
      <CenterNote
        title="Please set your own password"
        text="You signed in with a temporary password. Set your own password first, then your tools open here."
        action={
          crm ? (
            <a href={crm} className="btn-primary inline-flex h-10 items-center rounded-full px-5 text-sm font-semibold">
              Set password
            </a>
          ) : undefined
        }
      />
    );
  }

  const tools = launcherTools(ctx, installed);

  return (
    <Shell clinicName={clinicName} personName={firstName} title="Your tools" subtitle="Open a tool to start. Everything uses the same sign-in.">
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
        <section aria-label="Tools">
          {tools.length === 0 ? (
            <div className="raised p-6 text-center">
              <p className="font-display text-lg font-bold text-ink">No tools are open for you yet</p>
              <p className="mt-2 text-sm text-muted">Ask your admin for access, or see what AV Suite offers.</p>
              <Link href="/marketplace" className="btn-primary mt-5 inline-flex h-10 items-center gap-2 rounded-full px-5 text-sm font-semibold">
                <Store className="h-4 w-4" />
                Open marketplace
              </Link>
            </div>
          ) : (
            <ul className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              {tools.map((tool) => {
                const href = toolUrl(tool.key);
                const Icon = TOOL_ICON[tool.key];
                const body = (
                  <>
                    <span className={`${TILE_CLASS[tool.key]} grid h-14 w-14 place-items-center rounded-2xl`}>
                      <Icon className="h-6 w-6" />
                    </span>
                    <span className="mt-5 block font-display text-xl font-bold text-ink">{tool.name}</span>
                    <span className="mt-1 block text-sm text-muted">{tool.blurb}</span>
                    {href ? (
                      <span className="mt-5 inline-flex items-center gap-1 text-sm font-semibold text-grove">
                        Open
                        <ArrowUpRight className="h-4 w-4" />
                      </span>
                    ) : (
                      <span className="mt-5 block text-xs font-medium text-muted">Contact AV support to open this tool.</span>
                    )}
                  </>
                );
                return (
                  <li key={tool.key}>
                    {href ? (
                      <a href={href} className="raised block h-full p-5 sm:p-6" data-testid={`tool-${tool.key}`}>
                        {body}
                      </a>
                    ) : (
                      <div className="raised block h-full p-5 sm:p-6" data-testid={`tool-${tool.key}`}>
                        {body}
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          )}

          <Link href="/marketplace" className="raised mt-4 flex items-center gap-4 p-4 sm:p-5">
            <span className="tile-midnight grid h-11 w-11 shrink-0 place-items-center rounded-xl">
              <Store className="h-5 w-5" />
            </span>
            <span className="min-w-0 flex-1">
              <span className="block font-display text-base font-bold text-ink">Marketplace</span>
              <span className="block text-sm text-muted">See every AV Suite tool and ask for access.</span>
            </span>
            <ArrowUpRight className="h-5 w-5 shrink-0 text-grove" />
          </Link>
        </section>

        <aside>
          <Updates />
        </aside>
      </div>
    </Shell>
  );
}
