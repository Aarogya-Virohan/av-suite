import type { StorePostDetail } from './store-types';

/** JSON for a <script> tag. "<" is escaped, so text can never close the tag. */
export const jsonForScript = (value: unknown) => JSON.stringify(value).replace(/</g, '\\u003c');

export function articleJsonLd(post: StorePostDetail): object[] {
  const maker = { '@type': 'Organization', name: 'Aarogya Virohan' };
  const article = {
    '@context': 'https://schema.org',
    '@type': 'Article',
    headline: post.title,
    description: post.seoDescription ?? post.summary,
    author: post.author ? { '@type': 'Person', name: post.author } : maker,
    publisher: maker,
    ...(post.publishedAt ? { datePublished: post.publishedAt } : {}),
    // Bundled pictures have no full address here, so only uploaded ones are listed.
    ...(post.image && !post.image.url.startsWith('/') ? { image: [post.image.url] } : {}),
  };
  if (post.questions.length === 0) return [article];
  return [article, {
    '@context': 'https://schema.org',
    '@type': 'FAQPage',
    mainEntity: post.questions.map(({ question, answer }) => ({ '@type': 'Question', name: question, acceptedAnswer: { '@type': 'Answer', text: answer } })),
  }];
}
