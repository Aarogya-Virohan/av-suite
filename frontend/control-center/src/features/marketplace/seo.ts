import type { ArticleForm } from './forms';
import { isWebUrl } from './forms';

export interface SeoCheck {
  id: 'title' | 'description' | 'headings' | 'alt' | 'faq' | 'link' | 'slug';
  label: string;
  done: boolean;
  hint: string;
}

export const SEO_RULES = { title: [30, 60], description: [70, 160], headings: 2, slugLength: 60, slugWords: 6 } as const;

const within = (length: number, [min, max]: readonly [number, number]) => length >= min && length <= max;

/** Plain rules, advice only. Nothing here stops a save or a publish. */
export function seoChecklist(form: ArticleForm): SeoCheck[] {
  const title = (form.seo_title.trim() || form.title.trim()).length;
  const description = (form.seo_description.trim() || form.summary.trim()).length;
  const headings = form.blocks.filter((b) => b.type === 'heading' && b.text.trim()).length;
  const alts = [...(form.cover ? [form.cover_alt] : []), ...form.blocks.filter((b) => b.type === 'image' && b.picture).map((b) => b.alt)];
  const missingAlt = alts.filter((alt) => !alt.trim()).length;
  const slug = form.slug.trim();
  return [
    {
      id: 'title',
      label: 'Title length',
      done: within(title, SEO_RULES.title),
      hint: `${title} characters. ${SEO_RULES.title.join(' to ')} reads well in search results.`,
    },
    {
      id: 'description',
      label: 'Description length',
      done: within(description, SEO_RULES.description),
      hint: `${description} characters. ${SEO_RULES.description.join(' to ')} reads well in search results.`,
    },
    { id: 'headings', label: 'At least two headings', done: headings >= SEO_RULES.headings, hint: 'Headings help people find their place.' },
    {
      id: 'alt',
      label: 'Pictures are described',
      done: missingAlt === 0,
      hint: alts.length === 0 ? 'No pictures in this article.' : missingAlt === 0 ? 'Every picture has a description.' : `${missingAlt} without a description.`,
    },
    { id: 'faq', label: 'At least one question', done: form.questions.some((q) => q.first.trim() && q.second.trim()), hint: 'Answer something readers often ask.' },
    { id: 'link', label: 'One link', done: form.blocks.some((b) => b.type === 'link' && b.text.trim() && isWebUrl(b.url)), hint: 'Point to a page that helps the reader next.' },
    {
      id: 'slug',
      label: 'Short, clear web address',
      done: slug !== '' && slug.length <= SEO_RULES.slugLength && slug.split('-').length <= SEO_RULES.slugWords,
      hint: `Up to ${SEO_RULES.slugWords} words, for example calm-neck-at-work.`,
    },
  ];
}
