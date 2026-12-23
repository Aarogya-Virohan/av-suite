import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';
import { Newsletter, PostCard } from '../../../../components/store/Blog';
import { Picture, Quiet } from '../../../../components/store/Picture';
import { PostBody } from '../../../../components/store/PostBody';
import { articleJsonLd, jsonForScript } from '../../../../lib/json-ld';
import { getPost, getPosts, isLaunched } from '../../../../lib/server/store-api';

type Props = { params: Promise<{ slug: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const post = await getPost((await params).slug);
  return post && post !== 'missing' ? { title: post.seoTitle ?? post.title, description: post.seoDescription ?? post.summary } : {};
}

export default async function PostPage({ params }: Props) {
  const { slug } = await params;
  const [post, posts, launched] = await Promise.all([getPost(slug), getPosts(), isLaunched()]);
  if (post === 'missing') notFound();
  if (!post) return <main><section className="ah"><div className="w"><Quiet list={null} /></div></section></main>;
  const others = (posts ?? []).filter((entry) => entry.slug !== post.slug).slice(0, 3);
  return (
    <main>
      {articleJsonLd(post).map((entry, index) => <script key={index} type="application/ld+json" dangerouslySetInnerHTML={{ __html: jsonForScript(entry) }} />)}
      <article className="art w">
        <header><Link href="/blog">Blog</Link><h1>{post.title}</h1><p className="lead">{post.summary}</p><small>{post.reader}{post.reader && ', '}{post.minutes}{launched ? ' min read' : ' min read. Sample article.'}</small></header>
        <Picture className="cover" image={post.image} />
        <div className="body">
          <PostBody blocks={post.blocks} />
          {post.questions.length > 0 && <><h2>Questions people ask</h2>{post.questions.map((entry) => <details key={entry.question} open><summary>{entry.question}</summary><p>{entry.answer}</p></details>)}</>}
        </div>
      </article>
      <section className="w end">{others.length > 0 && <><div className="top"><h2>Read next</h2></div>
        <div className="posts even">{others.map((entry) => <PostCard key={entry.slug} post={entry} />)}</div></>}
        <Newsletter />
      </section>
    </main>
  );
}
