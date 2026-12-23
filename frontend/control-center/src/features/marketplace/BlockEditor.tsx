'use client';

import React, { useEffect, useRef, useState } from 'react';
import { ArrowDown, ArrowUp, Plus, Trash2 } from 'lucide-react';
import { Button } from '@/components/ui/brand';
import { STORE_LIMITS } from '@/lib/platform-api/types';
import { BLOCK_LABEL, BLOCK_TYPES, moveItem, newBlock, removeItem, type BlockType, type EditorBlock } from './blocks';
import { FieldMessage, iconButtonClass, TextField } from './fields';
import type { Errors } from './forms';
import { PictureField } from './PictureField';

type Change = (change: (blocks: EditorBlock[]) => EditorBlock[]) => void;

function BlockFields({ block, edit, onBusy }: { block: EditorBlock; edit: (patch: Partial<EditorBlock>) => void; onBusy: (by: 1 | -1) => void }) {
  const text = (label: string, rows?: number, hint?: string) => (
    <TextField label={label} rows={rows} hint={hint} max={block.type === 'list' ? undefined : STORE_LIMITS.text} value={block.text} onChange={(v) => edit({ text: v })} />
  );
  switch (block.type) {
    case 'heading':
      return text('Heading text');
    case 'text':
      return text('Text', 5);
    case 'list':
      return text('List', 4, 'One point per line.');
    case 'note':
      return (
        <>
          <TextField label="Note title" max={STORE_LIMITS.name} value={block.title} onChange={(title) => edit({ title })} />
          {text('Note text', 3)}
        </>
      );
    case 'link':
      return (
        <>
          {text('Link text')}
          <TextField label="Web address" inputMode="url" max={STORE_LIMITS.url} value={block.url} onChange={(url) => edit({ url })} hint="Starts with http:// or https://" />
        </>
      );
    case 'image':
      return (
        <>
          <PictureField label="Picture" picture={block.picture} alt={block.alt} onChange={(picture) => edit({ picture })} onBusy={onBusy} />
          <TextField label="Picture description" max={255} value={block.alt} onChange={(alt) => edit({ alt })} hint="Say what the picture shows, for people who cannot see it." />
        </>
      );
  }
}

/**
 * Article content. Every action is a normal button, so it works by keyboard;
 * after a move, an add or a remove the focus lands where work goes on.
 */
export function BlockEditor({ blocks, errors, onChange, onBusy }: { blocks: EditorBlock[]; errors: Errors; onChange: Change; onBusy: (by: 1 | -1) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const focusNext = useRef<string[]>([]);
  const [said, setSaid] = useState('');

  useEffect(() => {
    for (const selector of focusNext.current) {
      const target = box.current?.querySelector<HTMLElement>(selector);
      if (target && !(target as HTMLButtonElement).disabled) {
        target.focus();
        break;
      }
    }
    focusNext.current = [];
  }, [blocks]);

  const move = (block: EditorBlock, index: number, by: -1 | 1) => {
    const [first, second] = by < 0 ? ['up', 'down'] : ['down', 'up'];
    focusNext.current = [`[data-block="${block.key}"] [data-act="${first}"]`, `[data-block="${block.key}"] [data-act="${second}"]`];
    setSaid(`${BLOCK_LABEL[block.type]} moved to place ${index + 1 + by} of ${blocks.length}.`);
    onChange((all) => moveItem(all, block.key, by));
  };
  const remove = (block: EditorBlock, index: number) => {
    const neighbour = blocks[index + 1] ?? blocks[index - 1];
    focusNext.current = [...(neighbour ? [`[data-block="${neighbour.key}"] [data-act="remove"]`] : []), '[data-act="add"]'];
    setSaid(`${BLOCK_LABEL[block.type]} removed.`);
    onChange((all) => removeItem(all, block.key));
  };
  const add = (type: BlockType) => {
    const block = newBlock(type);
    focusNext.current = [`[data-block="${block.key}"] :is(input, textarea)`];
    setSaid(`${BLOCK_LABEL[type]} added.`);
    onChange((all) => [...all, block]);
  };

  return (
    <div ref={box} className="space-y-3">
      <p className="sr-only" aria-live="polite">
        {said}
      </p>
      {blocks.length === 0 ? <p className="rounded-xl border border-dashed border-line px-4 py-6 text-center text-sm text-muted">Nothing here yet. Add the first block below.</p> : null}
      {blocks.map((block, i) => {
        const name = `${BLOCK_LABEL[block.type]}, place ${i + 1}`;
        return (
          <section key={block.key} data-block={block.key} aria-label={name} className="rounded-xl border border-line bg-canvas/60 p-3 sm:p-4">
            <div className="mb-3 flex items-center gap-2">
              <h3 className="mr-auto text-xs font-bold text-ink-2">
                {i + 1}. {BLOCK_LABEL[block.type]}
              </h3>
              <button type="button" data-act="up" className={iconButtonClass} disabled={i === 0} aria-label={`Move up: ${name}`} onClick={() => move(block, i, -1)}>
                <ArrowUp className="h-4 w-4" />
              </button>
              <button type="button" data-act="down" className={iconButtonClass} disabled={i === blocks.length - 1} aria-label={`Move down: ${name}`} onClick={() => move(block, i, 1)}>
                <ArrowDown className="h-4 w-4" />
              </button>
              <button type="button" data-act="remove" className={iconButtonClass} aria-label={`Remove: ${name}`} onClick={() => remove(block, i)}>
                <Trash2 className="h-4 w-4" />
              </button>
            </div>
            <div className="space-y-3">
              <BlockFields block={block} onBusy={onBusy} edit={(patch) => onChange((all) => all.map((b) => (b.key === block.key ? { ...b, ...patch } : b)))} />
            </div>
            <FieldMessage error={errors[`blocks.${i}`]} />
          </section>
        );
      })}
      <div role="group" aria-label="Add a block" className="flex flex-wrap gap-2">
        {BLOCK_TYPES.map((type) => (
          <Button key={type} type="button" variant="secondary" data-act="add" className="px-3" disabled={blocks.length >= STORE_LIMITS.blocks} onClick={() => add(type)}>
            <Plus className="h-4 w-4" />
            {BLOCK_LABEL[type]}
          </Button>
        ))}
      </div>
    </div>
  );
}
