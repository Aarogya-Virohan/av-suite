import type { Metadata } from 'next';
import { Newsletter, PostList } from '../../../components/store/Blog';
import { Quiet } from '../../../components/store/Picture';
import { getPosts } from '../../../lib/server/store-api';
import { picture } from '../../../lib/store-types';

export const metadata: Metadata = { title: 'Blog', description: 'Short reads for physiotherapists and clinic owners, and our monthly newsletter.' };

export default async function BlogPage() {
  const posts = await getPosts();
  return (
    <main>
      <section className="eh"><img src={picture('journal')} alt="" /><h1>Blog</h1><p>Short reads for physiotherapists and clinic owners.</p></section>
      <section className="w end">{posts?.length ? <PostList posts={posts} /> : <Quiet list={posts} />}<Newsletter /></section>
    </main>
  );
}
