import type { BlockIn, BlockOut } from '@/lib/platform-api/types';

export const BLOCK_TYPES = ['heading', 'text', 'list', 'note', 'image', 'link'] as const;
export type BlockType = (typeof BLOCK_TYPES)[number];
export const BLOCK_LABEL: Record<BlockType, string> = {
  heading: 'Heading',
  text: 'Text',
  list: 'List',
  note: 'Note',
  image: 'Picture',
  link: 'Link',
};

export interface Picture {
  path: string;
  url: string;
}

/** One block on screen. A flat record: each type uses only its own fields. List items are one per line. */
export interface EditorBlock {
  key: string;
  type: BlockType;
  title: string;
  text: string;
  url: string;
  alt: string;
  picture: Picture | null;
}

let counter = 0;
export const newKey = () => `k${(counter += 1)}`;

export function newBlock(type: BlockType): EditorBlock {
  return { key: newKey(), type, title: '', text: '', url: '', alt: '', picture: null };
}

export function toEditorBlock(block: BlockOut): EditorBlock {
  const empty = newBlock(block.type);
  switch (block.type) {
    case 'list':
      return { ...empty, text: block.items.join('\n') };
    case 'image':
      return { ...empty, alt: block.alt, picture: { path: block.path, url: block.url } };
    case 'note':
      return { ...empty, title: block.title, text: block.text };
    case 'link':
      return { ...empty, text: block.text, url: block.url };
    default:
      return { ...empty, text: block.text };
  }
}

export const listItems = (text: string) => text.split('\n').map((line) => line.trim()).filter(Boolean);

/** What is sent: only the fields of the block type, and a picture as path + alt (never its url). */
export function toBlockIn(block: EditorBlock): BlockIn {
  const text = block.text.trim();
  switch (block.type) {
    case 'list':
      return { type: 'list', items: listItems(block.text) };
    case 'image':
      return { type: 'image', path: block.picture?.path ?? '', alt: block.alt.trim() };
    case 'note':
      return { type: 'note', title: block.title.trim(), text };
    case 'link':
      return { type: 'link', text, url: block.url.trim() };
    default:
      return { type: block.type, text };
  }
}

/** Moves one entry by one place. At the edge the same list comes back. */
export function moveItem<T extends { key: string }>(items: T[], key: string, by: -1 | 1): T[] {
  const from = items.findIndex((i) => i.key === key);
  const to = from + by;
  if (from < 0 || to < 0 || to >= items.length) return items;
  const next = [...items];
  [next[from], next[to]] = [next[to], next[from]];
  return next;
}

export function removeItem<T extends { key: string }>(items: T[], key: string): T[] {
  return items.filter((i) => i.key !== key);
}
