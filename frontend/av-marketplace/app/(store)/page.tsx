import Link from 'next/link';
import { Newsletter, PostCard } from '../../components/store/Blog';
import { EquipmentRail } from '../../components/store/Equipment';
import { HeroVideo } from '../../components/store/HeroVideo';
import { Picture, Quiet } from '../../components/store/Picture';
import { ToolCard } from '../../components/store/ToolCard';
import { getEquipment, getPosts, getSiteItems, getTools } from '../../lib/server/store-api';

const steps = [
  ['Choose your tools', 'One or several. You can add more from your account.'],
  ['Pay online', 'The invoice is saved in your account.'],
  ['Check your email', 'Your sign-in details arrive with a link.'],
  ['Set your password', 'Add your team and open your first patient.'],
];

const questions = [
  ['Can I buy only one tool?', 'Yes. You pay only for the tools you choose.'],
  ['Can I add another tool later?', 'Yes, from My account at any time.'],
  ['Do my patients need an account?', 'No. They open a link on their phone.'],
];

export default async function HomePage() {
  const [toolList, equipment, posts, siteItems] = await Promise.all([getTools(), getEquipment(), getPosts(), getSiteItems()]);
  const tools = toolList ?? [];
  const sites = siteItems && siteItems.websites;
  const clinical = tools.filter((tool) => tool.group === 'clinical');
  const ready = clinical.filter((tool) => !tool.comingSoon);
  const soon = clinical.filter((tool) => tool.comingSoon);
  const management = tools.filter((tool) => tool.group === 'management');
  return (
    <main>
      <section className="hero">
        <HeroVideo />
        <div className="ht">
          <h1>Everything your physio clinic runs on</h1>
          <p>Software to assess, treat and manage. Equipment to work with. Take one piece, or the whole clinic.</p>
          <div><Link className="b b3" href="/#tools">Explore tools</Link><Link className="b b4" href="/equipment">Shop equipment</Link></div>
        </div>
        {tools.length > 0 && <nav className="dock" aria-label="Tools">
          {tools.map((tool) => <Link key={tool.slug} href={`/tools/${tool.slug}`}><Picture image={tool.image} /><span>{tool.name}<small>{tool.comingSoon ? 'Coming soon' : tool.verb}</small></span></Link>)}
        </nav>}
      </section>

      <section className="sec w" id="tools">
        <div className="top"><div><h2>Clinical tools, one patient record</h2><p className="lead">Start with the one your clinic needs today. The rest fit in when you are ready.</p></div></div>
        <Quiet list={toolList} />
        <div className="bento">
          {ready.map((tool) => <ToolCard key={tool.slug} tool={tool} size="third" />)}
          {soon.map((tool) => <ToolCard key={tool.slug} tool={tool} size="half" />)}
        </div>
        {management.length > 0 && <>
          <div className="top second"><div><h2>Running the clinic</h2><p className="lead">The front desk, the diary and the money.</p></div></div>
          <div className="bento">{management.map((tool) => <ToolCard key={tool.slug} tool={tool} size="full" />)}</div>
        </>}
      </section>

      <section className="net" id="websites"><div className="w g">
        <div><h2>More from Aarogya Virohan</h2><p className="lead">The same team, on its other websites.</p></div>
        <Quiet list={sites} />
        {sites?.map((site) => {
          const body = <><h3>{site.title}</h3><p>{site.text}</p><b>{site.url ? site.buttonLabel ?? 'Visit website' : 'Link coming soon'}</b></>;
          return site.url ? <a key={site.title} className="site" href={site.url} rel="noopener noreferrer">{body}</a> : <div key={site.title} className="site">{body}</div>;
        })}
      </div></section>

      <section className="sec eq-home"><EquipmentRail products={equipment ?? []}><Link className="b b1" href="/equipment">See all equipment</Link></EquipmentRail><div className="w"><Quiet list={equipment} /></div></section>

      <section className="sec w blog-home">
        <div className="top"><div><h2>From our blog</h2><p className="lead">Short reads for physiotherapists and clinic owners.</p></div><Link className="b b2" href="/blog">See all articles</Link></div>
        <Quiet list={posts} />
        <div className="posts">{posts?.slice(0, 3).map((post, index) => <PostCard key={post.slug} post={post} lead={index === 0} />)}</div>
        <Newsletter />
      </section>

      <section className="how sec"><div className="w"><div className="top"><h2>From payment to first patient</h2></div>
        <ol>{steps.map(([title, text]) => <li key={title}><h3>{title}</h3><p>{text}</p></li>)}</ol>
      </div></section>

      <section className="sec w qa" id="questions"><h2>Common questions</h2><div>
        {questions.map(([question, answer], index) => <details key={question} open={index === 0}><summary>{question}</summary><p>{answer}</p></details>)}
      </div></section>
    </main>
  );
}
