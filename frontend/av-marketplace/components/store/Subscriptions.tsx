'use client';

// My account: what the clinic pays for, and its invoices.
import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import { invoiceRows, paymentLink, STATUS_TEXT, subscriptionRows, type InvoiceRow, type SubscriptionRow } from '../../lib/account';
import { toolCartItem } from '../../lib/cart';
import { itemsOfTools } from '../../lib/cart-pay';
import { payApi, readAnswer, type ApiAnswer } from '../../lib/pay-api';
import { problemText, TRY_LATER } from '../../lib/pay-text';
import type { StoreTool } from '../../lib/store-types';
import { useCart } from './Cart';
import { Quiet } from './Picture';

const api = payApi(undefined);

export function dateNote({ status, paidUntil }: SubscriptionRow): string {
  if (!paidUntil) return '';
  if (status === 'ending') return `The paid period ends on ${paidUntil}`;
  return status === 'ended' ? `Was paid until ${paidUntil}` : `Paid until ${paidUntil}`;
}

export function cancelText({ paidUntil }: SubscriptionRow): string {
  return `The automatic payment stops now. ${paidUntil ? `Your tools stay open until at least ${paidUntil}.` : 'Your tools stay open until the date they already have.'} This cannot be undone. You can buy the tools again later.`;
}

function CancelDialog({ row, onClose, onDone }: { row: SubscriptionRow; onClose: () => void; onDone: (words: string) => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<ApiAnswer | null>(null);
  useEffect(() => { if (!dialog.current?.open) dialog.current?.showModal(); }, []);

  async function cancel() {
    if (busy) return;
    setBusy(true);
    setProblem(null);
    const answer = await api.cancel(row.id);
    setBusy(false);
    if (answer.status === 200) onDone(`${row.names}: the automatic payment is stopped.`);
    else setProblem(answer);
  }

  // It may still be running: only a success says that it has stopped.
  const words = problem && (problem.status === 0 || problem.status >= 500 ? 'We could not cancel this right now. Please try again.' : problemText(problem));
  return (
    <dialog ref={dialog} className="ask" aria-labelledby="cancel-title" onClose={onClose} onCancel={(event) => { if (busy) event.preventDefault(); }}>
      <h2 id="cancel-title">Cancel {row.names}?</h2>
      <p>{cancelText(row)}</p>
      <p role="status">{busy ? 'Cancelling. This can take a minute.' : words}</p>
      <div className="acts">
        <button type="button" className="b b1" disabled={busy} onClick={() => dialog.current?.close()}>Keep it</button>
        <button type="button" className="b b2" disabled={busy} onClick={() => void cancel()}>Cancel subscription</button>
        {problem?.status === 401 && <Link className="b b2" href="/login">Sign in</Link>}
      </div>
    </dialog>
  );
}

export function Subscriptions({ mine, store, reload }: { mine: ApiAnswer; store: StoreTool[]; reload: () => Promise<void> }) {
  const { addAll } = useCart();
  const [asked, setAsked] = useState<SubscriptionRow | null>(null);
  const [opening, setOpening] = useState<string | null>(null);
  const [message, setMessage] = useState('');
  const status = useRef<HTMLParagraphElement>(null);

  // Back from Razorpay's page: the browser may show this page as it was left.
  useEffect(() => {
    const onShow = (event: PageTransitionEvent) => { if (event.persisted) { setOpening(null); void reload(); } };
    window.addEventListener('pageshow', onShow);
    return () => window.removeEventListener('pageshow', onShow);
  }, [reload]);

  const rows = mine.status === 200 ? subscriptionRows(mine.data) : null;
  if (!rows) {
    // While payments are off, or for someone who may not see them, there is nothing here.
    const failed = store.some((tool) => tool.price) && (mine.status === 0 || mine.status >= 500) && mine.code !== 'PAYMENTS_NOT_AVAILABLE';
    return failed ? <div className="pn"><h2>Subscriptions</h2><Quiet list={null} /></div> : null;
  }
  if (!rows.length) return null;

  async function updatePayment(row: SubscriptionRow) {
    if (opening) return;
    setOpening(row.id);
    setMessage('');
    const answer = await api.paymentLink(row.id);
    const url = answer.status === 200 ? paymentLink(answer.data) : null;
    // In this tab: a new one opened after the answer would be stopped by a pop-up blocker.
    if (url) { window.location.assign(url); return; }
    setOpening(null);
    setMessage(answer.status === 200 ? TRY_LATER : problemText(answer));
    if ([401, 404, 409].includes(answer.status)) await reload();
  }

  function buyAgain(row: SubscriptionRow) {
    const { items, complete } = itemsOfTools(row.tools, store.filter((tool) => !tool.comingSoon).map(toolCartItem));
    if (complete) addAll(items);
    else setMessage('Not every tool of this subscription is in the store right now. Please contact AV support.');
  }

  return (
    <div className="pn">
      <h2>Subscriptions</h2>
      {rows.map((row) => (
        <div className="rw" key={row.id}>
          <div><b>{row.names}</b><small>{[STATUS_TEXT[row.status], row.amount].filter(Boolean).join(', ')}</small>{row.paidUntil && <small>{dateNote(row)}</small>}</div>
          {row.action === 'update_payment' && <button type="button" className="b b1" disabled={opening !== null} onClick={() => void updatePayment(row)} aria-label={`Update payment for ${row.names}`}>{opening === row.id ? 'Opening' : 'Update payment'}</button>}
          {row.action === 'buy_again' && <button type="button" className="b b1" onClick={() => buyAgain(row)} aria-label={`Buy ${row.names} again`}>Buy again</button>}
          {row.canCancel && <button type="button" className="b b2" onClick={() => { setMessage(''); setAsked(row); }} aria-label={`Cancel ${row.names}`}>Cancel</button>}
        </div>
      ))}
      <p role="status" tabIndex={-1} ref={status}>{message}</p>
      {asked && <CancelDialog key={asked.id} row={asked} onClose={() => setAsked(null)} onDone={(words) => {
        setAsked(null);
        setMessage(words);
        void reload().then(() => status.current?.focus());
      }} />}
    </div>
  );
}

function InvoiceLine({ invoice }: { invoice: InvoiceRow }) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');

  async function download() {
    if (busy) return;
    setBusy(true);
    setMessage('');
    try {
      const response = await fetch(`/api/platform/subscriptions/invoices/${invoice.id}/pdf`, { cache: 'no-store' });
      if (response.ok) {
        const url = URL.createObjectURL(await response.blob());
        const link = document.createElement('a');
        link.href = url;
        link.download = `${invoice.number.replace(/[^\w.-]+/g, '-')}.pdf`;
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 60_000);
      } else setMessage(problemText(readAnswer(response.status, await response.json().catch(() => null))));
    } catch {
      setMessage(problemText(readAnswer(0, null)));
    }
    setBusy(false);
  }

  return (
    <div className="rw">
      <div><b>{invoice.number}</b><small>{invoice.note}</small><small role="status">{message}</small></div>
      <button type="button" className="b b2" disabled={busy} onClick={() => void download()} aria-label={`Download invoice ${invoice.number}`}>{busy ? 'Please wait' : 'PDF'}</button>
    </div>
  );
}

export function Invoices({ mine }: { mine: ApiAnswer }) {
  const [rows, setRows] = useState<InvoiceRow[]>([]);
  // Asked only for a clinic that can see its payments, so nothing changes while they are off.
  useEffect(() => {
    if (mine.status !== 200) return;
    let current = true;
    void api.invoices().then((answer) => { if (current) setRows(answer.status === 200 ? invoiceRows(answer.data) : []); });
    return () => { current = false; };
  }, [mine]);
  return <div className="pn"><h2>Invoices</h2>{rows.length ? rows.map((row) => <InvoiceLine key={row.id} invoice={row} />) : <p>Your invoices will show here.</p>}</div>;
}
