import type { Metadata } from 'next';
import { Newsletter, PostList } from '../../../components/store/Blog';
import { image, posts } from '../../../data/store';

export const metadata: Metadata = { title: 'Blog', description: 'Short reads for physiotherapists and clinic owners, and our monthly newsletter.' };

export default function BlogPage() {
  return (
    <main>
      <section className="eh"><img src={image('journal')} alt="" /><h1>Blog</h1><p>Short reads for physiotherapists and clinic owners.</p></section>
      <section className="w end"><PostList posts={posts} /><Newsletter /></section>
    </main>
  );
}
