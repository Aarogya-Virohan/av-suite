'use client';

import Link from 'next/link';
import { useState, type FormEvent } from 'react';
import { subscribe } from '../../lib/newsletter';
import { picture, type StorePost } from '../../lib/store-types';
import { Picture } from './Picture';

export function PostCard({ post, lead = false }: { post: StorePost; lead?: boolean }) {
  return (
    <article className={`post${lead ? ' lead-post' : ''}`}>
      <i><Picture image={post.image} loading="lazy" /></i>
      <div><small>{post.topic}</small><h3><Link href={`/blog/${post.slug}`}>{post.title}</Link></h3><p>{post.summary}</p><small>{post.reader}{post.reader && ', '}{post.minutes} min read</small></div>
    </article>
  );
}

export function PostList({ posts }: { posts: StorePost[] }) {
  const [topic, setTopic] = useState('All');
  const topics = ['All', ...new Set(posts.map((post) => post.topic).filter(Boolean))];
  const shown = posts.filter((post) => topic === 'All' || post.topic === topic);
  return (
    <>
      <div className="fb"><div className="cats" role="group" aria-label="Topic">{topics.map((name) => <button type="button" key={name} aria-pressed={name === topic} onClick={() => setTopic(name)}>{name}</button>)}</div></div>
      <div className="posts">{shown.map((post, index) => <PostCard key={post.slug} post={post} lead={index === 0} />)}</div>
    </>
  );
}

export function Newsletter() {
  const [message, setMessage] = useState('');
  const [pending, setPending] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const email = String(new FormData(event.currentTarget).get('email') ?? '').trim();
    setPending(true);
    setMessage(await subscribe(process.env.NEXT_PUBLIC_API_URL, email));
    setPending(false);
  }
  return (
    <section className="news" id="newsletter">
      <img src={picture('journal')} alt="" loading="lazy" />
      <div>
        <h2>One useful email a month</h2>
        <p>New tools, new equipment and one idea to try in your clinic.</p>
        <form onSubmit={submit}><input type="email" name="email" autoComplete="email" required placeholder="you@clinic.com" aria-label="Your email" /><button className="b b3" disabled={pending}>Subscribe</button></form>
        <p className="ns">By subscribing you agree to get this email. You can stop it at any time.</p>
        <p role="status" className="ns">{message}</p>
      </div>
    </section>
  );
}
