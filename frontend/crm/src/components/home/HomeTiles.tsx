'use client';

import React from 'react';
import Link from 'next/link';
import { ClipboardList, Dumbbell, LayoutDashboard, Lock, PersonStanding } from 'lucide-react';
import { Card } from '../ui/brand';
import { cn } from '../../lib/cn';
import { TOOL_STATE_TEXT } from '../../features/hub/tools';
import type { HomeTile } from '../../features/hub/home';

const ICONS: Record<string, React.ElementType> = {
  crm: LayoutDashboard,
  exercises: Dumbbell,
  posture: PersonStanding,
  screening: ClipboardList,
};

function TileBody({ tile, disabled }: { tile: HomeTile; disabled: boolean }) {
  const Icon = ICONS[tile.key] ?? LayoutDashboard;
  return (
    <>
      <span className="grid h-11 w-11 shrink-0 place-items-center rounded-[12px] bg-grove-wash text-grove">
        <Icon className="h-5 w-5" strokeWidth={1.8} />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block font-display text-[15px] font-bold text-ink">{tile.label}</span>
        <span className="mt-0.5 block text-[13px] text-muted">{tile.description}</span>
        {disabled && (
          <span className="mt-1.5 flex items-center gap-1 text-xs font-medium text-ink-2">
            <Lock className="h-3 w-3" />
            {TOOL_STATE_TEXT['no-access']}
          </span>
        )}
      </span>
    </>
  );
}

const TILE_CLASS = 'flex min-h-[72px] items-center gap-4 p-4';

export function HomeTiles({ tiles }: { tiles: HomeTile[] }) {
  if (tiles.length === 0) {
    return (
      <Card className="p-6">
        <p className="text-sm text-muted">No tools are set up for your clinic yet.</p>
      </Card>
    );
  }
  return (
    <div data-testid="home-tiles" className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
      {tiles.map((tile) => {
        if (tile.state === 'no-access') {
          return (
            <Card
              key={tile.key}
              data-tool={tile.key}
              aria-disabled="true"
              className={cn(TILE_CLASS, 'cursor-not-allowed opacity-60')}
            >
              <TileBody tile={tile} disabled />
            </Card>
          );
        }
        const cls = cn(
          'rounded-2xl border border-line bg-card shadow-card transition-colors hover:border-teal-300',
          TILE_CLASS,
        );
        return tile.external ? (
          // Another tool is another Next app: normal link, full page load.
          <a key={tile.key} href={tile.href} data-tool={tile.key} className={cls}>
            <TileBody tile={tile} disabled={false} />
          </a>
        ) : (
          <Link key={tile.key} href={tile.href} data-tool={tile.key} className={cls}>
            <TileBody tile={tile} disabled={false} />
          </Link>
        );
      })}
    </div>
  );
}
