'use client';

import Link from 'next/link';
import type { PointerEvent } from 'react';
import { toolCartItem } from '../../lib/cart';
import type { StoreTool } from '../../lib/store-types';
import { AddButton } from './Cart';
import { Picture } from './Picture';

// The soft light on the card follows the pointer.
function followPointer(event: PointerEvent<HTMLElement>) {
  const box = event.currentTarget.getBoundingClientRect();
  event.currentTarget.style.setProperty('--x', `${event.clientX - box.left}px`);
  event.currentTarget.style.setProperty('--y', `${event.clientY - box.top}px`);
}

export function ToolCard({ tool, size }: { tool: StoreTool; size: 'third' | 'half' | 'full' }) {
  return (
    <article className={`t ${size}${tool.dark ? ' dk' : ''}`} onPointerMove={followPointer}>
      <div className="h"><h3><Link href={`/tools/${tool.slug}`}>{tool.name}</Link></h3><p>{tool.summary}</p></div>
      <Picture image={tool.image} />
      <div className="f">
        <span>{tool.comingSoon ? 'In development' : tool.price?.plan ?? 'Monthly plan'}<small>{tool.comingSoon ? 'Not on sale yet' : tool.price?.text ?? 'Price at launch'}</small></span>
        {tool.comingSoon ? <em className="soon">Coming soon</em> : <AddButton item={toolCartItem(tool)} />}
      </div>
    </article>
  );
}
