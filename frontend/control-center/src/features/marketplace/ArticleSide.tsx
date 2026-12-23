'use client';

import React from 'react';
import { Circle, CircleCheck } from 'lucide-react';
import { Card, CardHeader } from '@/components/ui/brand';
import { listItems, type EditorBlock } from './blocks';
import type { ArticleForm } from './forms';
import { StoreImage } from './PictureField';
import { seoChecklist } from './seo';

/** Advice only: nothing here stops a save or a publish. */
export function SeoChecklist({ form }: { form: ArticleForm }) {
  return (
    <Card className="p-5">
      <CardHeader title="Search checklist" />
      <p className="mb-3 text-xs text-muted">Tips to help people find this article. You can publish at any time.</p>
      <ul className="space-y-3">
        {seoChecklist(form).map((check) => (
          <li key={check.id} className="flex gap-2.5 text-sm">
            {check.done ? <CircleCheck className="mt-0.5 h-4 w-4 shrink-0 text-ok" aria-hidden="true" /> : <Circle className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" aria-hidden="true" />}
            <div className="min-w-0">
              <p className="font-semibold text-ink">
                {check.label}
                <span className="sr-only">{check.done ? ': done' : ': to do'}</span>
              </p>
              <p className="text-xs text-muted">{check.hint}</p>
            </div>
          </li>
        ))}
      </ul>
    </Card>
  );
}

/** Everything is shown as text, never as HTML. */
function PreviewBlock({ block }: { block: EditorBlock }) {
  switch (block.type) {
    case 'heading':
      return <h3 className="font-display text-lg font-bold">{block.text}</h3>;
    case 'text':
      return <p className="whitespace-pre-line">{block.text}</p>;
    case 'list':
      return (
        <ul className="list-disc space-y-1 pl-5">
          {listItems(block.text).map((line, i) => (
            <li key={i}>{line}</li>
          ))}
        </ul>
      );
    case 'note':
      return (
        <div className="rounded-xl bg-grove-wash p-4">
          <p className="font-semibold">{block.title}</p>
          <p className="whitespace-pre-line">{block.text}</p>
        </div>
      );
    case 'image':
      return <StoreImage url={block.picture?.url} alt={block.alt} className="h-52 w-full" />;
    case 'link':
      return (
        <p>
          <span className="font-semibold text-grove underline">{block.text}</span>
          <span className="block text-xs text-muted">{block.url}</span>
        </p>
      );
  }
}

export function ArticlePreview({ form }: { form: ArticleForm }) {
  const questions = form.questions.filter((q) => q.first.trim() || q.second.trim());
  return (
    <Card className="p-5 sm:p-8">
      <CardHeader title="Preview" />
      <article className="mx-auto max-w-2xl space-y-4 break-words text-[15px] leading-relaxed text-ink">
        {form.topic ? <p className="text-xs font-semibold text-grove">{form.topic}</p> : null}
        <h2 className="font-display text-2xl font-bold">{form.title || 'Title'}</h2>
        {form.author_name ? <p className="text-xs text-muted">{form.author_name}</p> : null}
        <p className="text-ink-2">{form.summary}</p>
        {form.cover ? <StoreImage url={form.cover.url} alt={form.cover_alt} className="h-60 w-full" /> : null}
        {form.blocks.map((block) => (
          <PreviewBlock key={block.key} block={block} />
        ))}
        {questions.length > 0 ? (
          <section className="space-y-3 border-t border-line pt-4">
            <h3 className="font-display text-lg font-bold">Questions</h3>
            {questions.map((q) => (
              <div key={q.key}>
                <p className="font-semibold">{q.first}</p>
                <p className="whitespace-pre-line text-ink-2">{q.second}</p>
              </div>
            ))}
          </section>
        ) : null}
      </article>
    </Card>
  );
}
