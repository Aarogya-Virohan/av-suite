'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { accountTools, installedKeys, toolsHomeUrl, type Answer } from '../../lib/account';
import { toolCartItem } from '../../lib/cart';
import type { StoreImage, StoreTool } from '../../lib/store-types';
import { errorCode, isRecord, text } from '../../lib/values';
import { AddButton } from './Cart';
import { Picture, Quiet } from './Picture';

type View =
  | { name: 'loading' | 'signed-out' | 'down' | 'crm' | 'paused' }
  | { name: 'ready'; clinic: string; installed: Answer; mine: Answer };

async function read(path: string): Promise<Answer & { code: string | null }> {
  try {
    const response = await fetch(`/api/platform/${path}`, { cache: 'no-store', headers: { Accept: 'application/json' } });
    const payload: unknown = await response.json().catch(() => null);
    return { status: response.status, data: isRecord(payload) ? payload.data : null, code: errorCode(payload) };
  } catch {
    return { status: 0, data: null, code: null };
  }
}

async function load(): Promise<View> {
  const [me, installed, mine] = await Promise.all([read('me'), read('marketplace/installed'), read('subscriptions/mine')]);
  if (me.status === 401) return { name: 'signed-out' };
  if (me.status === 403) return { name: me.code === 'PASSWORD_CHANGE_REQUIRED' || me.code === 'TWO_STEP_SETUP_REQUIRED' ? 'crm' : 'paused' };
  if (me.status !== 200 || !isRecord(me.data)) return { name: 'down' };
  const workspace = me.data.active_workspace;
  return { name: 'ready', clinic: (isRecord(workspace) && text(workspace.name)) || 'My account', installed, mine };
}

const HEAD = {
  loading: ['My account', 'Loading your account.'],
  'signed-out': ['My account', 'Sign in with your AV Suite account to see your tools.'],
  down: ['My account', 'We could not load your account right now. Please try again in a few minutes.'],
  crm: ['My account', 'There is one step to finish in the CRM first. Then sign in here again.'],
  paused: ['My account', 'This clinic account is paused. Please contact AV support.'],
};

function Row({ image, name, note, children }: { image: StoreImage | null; name: string; note: string; children?: React.ReactNode }) {
  return <div className="rw"><Picture image={image} /><div><b>{name}</b><small>{note}</small></div>{children}</div>;
}

/** Only for a clinic with at least one active tool, and only when the CRM address is set. */
export function OpenTools({ crmUrl, owned }: { crmUrl: string | null; owned: unknown[] | null }) {
  const href = toolsHomeUrl(crmUrl);
  if (!href || !owned?.length) return null;
  return <div className="open-tools"><a className="b b1" href={href} rel="noopener noreferrer">Open my tools</a><small>You may need to sign in once more.</small></div>;
}

export function Account({ hasSession, store, crmUrl }: { hasSession: boolean; store: StoreTool[] | null; crmUrl: string | null }) {
  const [view, setView] = useState<View>({ name: hasSession ? 'loading' : 'signed-out' });
  const [problem, setProblem] = useState('');

  useEffect(() => {
    if (!hasSession) return;
    let current = true;
    void load().then((next) => { if (current) setView(next); });
    return () => { current = false; };
  }, [hasSession]);

  async function signOut() {
    setProblem('');
    const done = await fetch('/api/session/logout', { method: 'POST', cache: 'no-store' }).then((response) => response.ok, () => false);
    if (done) setView({ name: 'signed-out' });
    else setProblem('Sign out did not work. Please try again.');
  }

  const loaded = view.name === 'ready' && view.installed.status === 200;
  const owned = loaded ? accountTools(view.installed.data, view.mine, store ?? []) : null;
  const [title, lead] = view.name === 'ready' ? [view.clinic, 'Your AV Suite account.'] : HEAD[view.name];
  const head = (
    <section className="ah"><div className="w">
      <div><h1>{title}</h1><p className="lead">{lead}</p>{problem && <p role="status">{problem}</p>}</div>
      {view.name === 'signed-out' && <Link className="b b1" href="/login">Sign in</Link>}
      {view.name === 'crm' && crmUrl && <a className="b b1" href={crmUrl} rel="noopener noreferrer">Open the CRM</a>}
      {view.name !== 'signed-out' && view.name !== 'loading' && <div className="acts"><OpenTools crmUrl={crmUrl} owned={owned} /><button type="button" className="b b2" onClick={() => void signOut()}>Sign out</button></div>}
    </div></section>
  );
  if (view.name !== 'ready') return <>{head}<section className="w end" /></>;

  const keys = installedKeys(view.installed.data);
  const more = store && store.filter((tool) => !tool.productKey || !keys.includes(tool.productKey));
  return (
    <>
      {head}
      <section className="w ac">
        <div>
          <div className="pn"><h2>Your tools</h2><Quiet list={owned} />{owned?.map((tool) => <Row key={tool.key} image={tool.image} name={tool.name} note={tool.note} />)}</div>
          {/* Without the clinic's own list we cannot know what is missing from it. */}
          {loaded && (!more || more.length > 0) && <div className="pn"><h2>Add to your clinic</h2><Quiet list={more} />{more?.map((tool) => (
            <Row key={tool.slug} image={tool.image} name={tool.name} note={tool.comingSoon ? 'In development' : tool.price ? `${tool.price.plan}, ${tool.price.text}` : 'Price at launch'}>{tool.comingSoon ? <em className="soon">Coming soon</em> : <AddButton item={toolCartItem(tool)} />}</Row>
          ))}</div>}
        </div>
        <div>
          <div className="pn"><h2>Invoices</h2><p>Your invoices will show here.</p></div>
          <div className="pn"><h2>Equipment orders</h2><p>Your orders will show here.</p></div>
        </div>
      </section>
    </>
  );
}
