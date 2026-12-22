import type { Metadata } from 'next';
import { AddButton } from '../../../components/store/Cart';
import { image, tools, type StoreTool } from '../../../data/store';

export const metadata: Metadata = { title: 'My account' };

// SAMPLE: shows the layout only. No sign-in and no real clinic data here yet.
const owned = ['posture', 'crm'];

function Row({ tool, note, children }: { tool: StoreTool; note: string; children?: React.ReactNode }) {
  return <div className="rw"><img src={image(tool.image)} alt="" /><div><b>{tool.name}</b><small>{note}</small></div>{children}</div>;
}

export default function AccountPage() {
  return (
    <main>
      <section className="ah"><div className="w"><div><h1>Sample Physio Clinic</h1><p className="lead">This is a sample account. Sign-in opens at launch.</p></div></div></section>
      <section className="w ac">
        <div>
          <div className="pn"><h2>Your tools</h2>{tools.filter((tool) => owned.includes(tool.slug)).map((tool) => <Row key={tool.slug} tool={tool} note="Paid until 23/01/2027" />)}</div>
          <div className="pn"><h2>Add to your clinic</h2>{tools.filter((tool) => !owned.includes(tool.slug)).map((tool) => (
            <Row key={tool.slug} tool={tool} note={tool.comingSoon ? 'In development' : 'Price at launch'}>{tool.comingSoon ? <em className="soon">Coming soon</em> : <AddButton slug={tool.slug} name={tool.name} />}</Row>
          ))}</div>
        </div>
        <div>
          <div className="pn"><h2>Invoices</h2><div className="rw"><div><b>23/12/2026</b><small>Posture Analysis and CRM</small></div></div></div>
          <div className="pn"><h2>Equipment orders</h2><div className="rw"><img src={image('bands')} alt="" /><div><b>Resistance bands</b><small>On the way</small></div></div></div>
        </div>
      </section>
    </main>
  );
}
