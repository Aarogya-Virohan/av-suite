import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';
import { Newsletter, PostCard } from '../../../../components/store/Blog';
import { findPost, image, posts, type PostBlock } from '../../../../data/store';

type Props = { params: Promise<{ slug: string }> };

export const dynamicParams = false;
export const generateStaticParams = () => posts.map(({ slug }) => ({ slug }));

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const post = findPost((await params).slug);
  return post ? { title: post.title, description: post.summary } : {};
}

function Block({ block }: { block: PostBlock }) {
  switch (block.type) {
    case 'heading': return <h2>{block.text}</h2>;
    case 'text': return <p>{block.text}</p>;
    case 'list': return <ul>{block.items.map((item) => <li key={item}>{item}</li>)}</ul>;
    case 'note': return <aside><b>{block.title}</b><p>{block.text}</p></aside>;
    case 'image': return <img src={image(block.image)} alt={block.alt} />;
  }
}

export default async function PostPage({ params }: Props) {
  const post = findPost((await params).slug);
  if (!post) notFound();
  return (
    <main>
      <article className="art w">
        <header><Link href="/blog">Blog</Link><h1>{post.title}</h1><p className="lead">{post.summary}</p><small>{post.reader}, {post.minutes} min read. Sample article.</small></header>
        <img className="cover" src={image(post.image)} alt="" />
        <div className="body">
          {post.blocks.map((block, index) => <Block key={index} block={block} />)}
          {post.questions.length > 0 && <><h2>Questions people ask</h2>{post.questions.map((entry) => <details key={entry.question} open><summary>{entry.question}</summary><p>{entry.answer}</p></details>)}</>}
        </div>
      </article>
      <section className="w end"><div className="top"><h2>Read next</h2></div>
        <div className="posts even">{posts.filter((entry) => entry.slug !== post.slug).slice(0, 3).map((entry) => <PostCard key={entry.slug} post={entry} />)}</div>
        <Newsletter />
      </section>
    </main>
  );
}
