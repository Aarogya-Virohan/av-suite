import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { AddButton } from '../../../../components/store/Cart';
import { Picture, Quiet } from '../../../../components/store/Picture';
import { toolCartItem } from '../../../../lib/cart';
import { getTools } from '../../../../lib/server/store-api';

type Props = { params: Promise<{ slug: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  const tool = (await getTools())?.find((entry) => entry.slug === slug);
  return tool ? { title: tool.seoTitle ?? tool.name, description: tool.seoDescription ?? tool.summary } : {};
}

export default async function ToolPage({ params }: Props) {
  const { slug } = await params;
  const tools = await getTools();
  if (!tools) return <main className="tv"><section className="ah"><div className="w"><Quiet list={null} /></div></section></main>;
  const tool = tools.find((entry) => entry.slug === slug);
  if (!tool) notFound();
  return (
    <main className="tv">
      <section className="pic">
        <Picture image={tool.image} />
        <div className="buy">
          <h1>{tool.name}</h1><p>{tool.summary}</p>
          {tool.comingSoon ? <em className="soon">Coming soon</em> : <AddButton item={toolCartItem(tool)} />}
          <small>{tool.comingSoon ? 'We will open this when it is ready for clinics.' : tool.price ? `${tool.price.plan}. ${tool.price.text}.` : 'Monthly plan. Price at launch.'}</small>
        </div>
      </section>
      <section className="sec w"><div className="top"><h2>{tool.comingSoon ? 'What it will do' : 'What changes in your clinic'}</h2></div>
        <div className="out">{tool.outcomes.map((outcome) => <div key={outcome.title}><h3>{outcome.title}</h3><p>{outcome.text}</p></div>)}</div>
      </section>
    </main>
  );
}
