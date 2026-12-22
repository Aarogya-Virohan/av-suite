import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { AddButton } from '../../../../components/store/Cart';
import { findTool, image, tools } from '../../../../data/store';

type Props = { params: Promise<{ slug: string }> };

export const dynamicParams = false;
export const generateStaticParams = () => tools.map(({ slug }) => ({ slug }));

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const tool = findTool((await params).slug);
  return tool ? { title: tool.name, description: tool.summary } : {};
}

export default async function ToolPage({ params }: Props) {
  const tool = findTool((await params).slug);
  if (!tool) notFound();
  return (
    <main className="tv">
      <section className="pic">
        <img src={image(tool.image)} alt="" />
        <div className="buy">
          <h1>{tool.name}</h1><p>{tool.summary}</p>
          {tool.comingSoon ? <em className="soon">Coming soon</em> : <AddButton slug={tool.slug} name={tool.name} />}
          <small>{tool.comingSoon ? 'We will open this when it is ready for clinics.' : 'Monthly plan. Price at launch.'}</small>
        </div>
      </section>
      <section className="sec w"><div className="top"><h2>{tool.comingSoon ? 'What it will do' : 'What changes in your clinic'}</h2></div>
        <div className="out">{tool.outcomes.map((outcome) => <div key={outcome.title}><h3>{outcome.title}</h3><p>{outcome.text}</p></div>)}</div>
      </section>
    </main>
  );
}
