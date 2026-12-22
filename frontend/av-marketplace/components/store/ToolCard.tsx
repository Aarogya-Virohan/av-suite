'use client';

import Link from 'next/link';
import type { PointerEvent } from 'react';
import { image, type StoreTool } from '../../data/store';
import { AddButton } from './Cart';

// The soft light on the card follows the pointer.
function followPointer(event: PointerEvent<HTMLElement>) {
  const box = event.currentTarget.getBoundingClientRect();
  event.currentTarget.style.setProperty('--x', `${event.clientX - box.left}px`);
  event.currentTarget.style.setProperty('--y', `${event.clientY - box.top}px`);
}

export function ToolCard({ tool, size }: { tool: StoreTool; size: 'third' | 'half' | 'full' }) {
  return (
    <article className={`t ${size}${tool.dark ? ' dk' : ''}`} onPointerMove={followPointer}>
      <img src={image(tool.image)} alt="" />
      <div className="h"><h3><Link href={`/tools/${tool.slug}`}>{tool.name}</Link></h3><p>{tool.summary}</p></div>
      <div className="f">
        <span>{tool.comingSoon ? 'In development' : 'Monthly plan'}<small>{tool.comingSoon ? 'Not on sale yet' : 'Price at launch'}</small></span>
        {tool.comingSoon ? <em className="soon">Coming soon</em> : <AddButton slug={tool.slug} name={tool.name} />}
      </div>
    </article>
  );
}
