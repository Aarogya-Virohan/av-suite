'use client';

// Where a new clinic waits for its account after paying (SUBSCRIPTIONS_API.md, section 4).
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { followNewClinic, pageClock, type NewClinicEnd } from '../../lib/follow';
import { payApi, readMail, type LoginMail, type StatusAnswer } from '../../lib/pay-api';
import { paidCheckoutId } from '../../lib/pay-store';
import { problemText } from '../../lib/pay-text';
import { useCart } from './Cart';

const api = payApi(process.env.NEXT_PUBLIC_API_URL);
const SEND_AGAIN_MS = 60_000;

const MAIL_TEXT = {
  sent: (email: string) => `We sent your sign-in details to ${email}. Please look in your inbox and spam.`,
  sending: (email: string) => `Your sign-in details are on their way to ${email}. Please look in your inbox and spam.`,
  not_sent: (email: string) => `The email to ${email} has not gone out yet. We keep trying. You can also send it again.`,
  done: () => 'Your sign-in is already set up. You can sign in to the CRM.',
};

/** `end` is null while we are still asking. */
export function paidWords(answer: StatusAnswer | null, end: NewClinicEnd | null): [string, string] {
  if (answer?.status === 'ready') return ['Your tools are ready', 'Thank you. We received your payment.'];
  if (answer?.status === 'received') return ['We received your payment', answer.message || 'AV support will finish setting up your account.'];
  if (answer?.status === 'closed') return ['This checkout is closed', answer.message || 'Please start again from your cart.'];
  if (end === 'unknown') return ['We could not find this order', 'If you have paid, please do not pay again. Contact AV support and we will help you.'];
  if (end === 'late') return ['We are confirming your payment', 'This is taking longer than usual. Please do not pay again. Contact AV support and we will help you.'];
  return ['We are confirming your payment', answer?.status === 'processing'
    ? 'Your account is being set up. This can take a few minutes. Please do not pay again.'
    : 'This can take a few minutes. You can keep this page open. Please do not pay again.'];
}

function Mail({ id, first, crmUrl, askStatus }: { id: string; first: LoginMail; crmUrl: string | null; askStatus: () => void }) {
  const [mail, setMail] = useState(first);
  const [message, setMessage] = useState('');
  const [sending, setSending] = useState(false);
  const [stopped, setStopped] = useState(false);
  const [sentAt, setSentAt] = useState(() => Date.now());
  const [canSend, setCanSend] = useState(false);

  useEffect(() => { setMail(first); }, [first.email, first.state]);
  useEffect(() => {
    setCanSend(false);
    const timer = setTimeout(() => setCanSend(true), SEND_AGAIN_MS);
    return () => clearTimeout(timer);
  }, [sentAt]);

  async function sendAgain() {
    if (sending) return;
    setSending(true);
    setMessage('');
    const answer = await api.sendLogin(id);
    setSending(false);
    const next = answer.status === 200 ? readMail(answer.data) : null;
    if (next) {
      setMail(next);
      setSentAt(Date.now());
      if (next.state === 'sending' || next.state === 'not_sent') askStatus();
      if (next.state === 'sent') setMessage('We sent a new email. Please use the newest one: the password in the earlier email no longer works.');
      return;
    }
    if (answer.code === 'LOGIN_ALREADY_SET') { setMail({ ...mail, state: 'done' }); return; }
    setMessage(problemText(answer));
    if (answer.code === 'CHECKOUT_NOT_READY') askStatus();
    if (answer.code === 'LOGIN_MAIL_LIMIT' || answer.code === 'NOT_FOUND') setStopped(true);
  }

  return (
    <>
      <h2>{mail.state === 'done' ? 'Sign in' : 'Check your email'}</h2>
      <p role="status">{MAIL_TEXT[mail.state](mail.email)}</p>
      {mail.state !== 'done' && <p>The first time you sign in, you choose your own password.</p>}
      <div className="acts">
        {crmUrl && <a className="b b1" href={crmUrl} rel="noopener noreferrer">Open the CRM</a>}
        {mail.state !== 'done' && !stopped && canSend && <button type="button" className="b b2" disabled={sending} onClick={() => void sendAgain()}>{sending ? 'Sending' : 'Send again'}</button>}
      </div>
      {mail.state !== 'done' && !stopped && !canSend && <p>No email yet? You can send it again after one minute.</p>}
      <p role="status">{message}</p>
    </>
  );
}

export function Paid({ crmUrl }: { crmUrl: string | null }) {
  const { proofOf, finish, open } = useCart();
  // undefined = not read yet, null = no payment in this tab.
  const [id, setId] = useState<string | null | undefined>(undefined);
  const [answer, setAnswer] = useState<StatusAnswer | null>(null);
  const [end, setEnd] = useState<NewClinicEnd | null>(null);
  const [round, setRound] = useState(0);

  useEffect(() => { setId(paidCheckoutId()); }, []);
  useEffect(() => {
    if (!id) return;
    let current = true;
    setEnd(null);
    void followNewClinic(api, id, round === 0 ? proofOf(id) : null, setAnswer, pageClock(() => current)).then((next) => { if (current) setEnd(next); });
    return () => { current = false; };
  }, [id, round, proofOf]);

  const status = answer?.status;
  useEffect(() => {
    if (id && (status === 'ready' || status === 'received' || status === 'closed')) finish(id, status !== 'closed');
  }, [id, status, finish]);

  const [title, lead] = id === null ? ['Your order', 'There is no payment to show here.'] : id === undefined ? ['Your order', 'Loading your order.'] : paidWords(answer, end);
  const again = () => setRound((count) => count + 1);
  return (
    <section className="ah si"><div className="w">
      <div className="si-text" role="status"><h1>{title}</h1><p className="lead">{lead}</p></div>
      {status === 'ready' && id && <div className="pn order">{answer.mail
        ? <Mail id={id} first={answer.mail} crmUrl={crmUrl} askStatus={again} />
        : <><h2>Sign in</h2>{crmUrl && <a className="b b1" href={crmUrl} rel="noopener noreferrer">Open the CRM</a>}</>}</div>}
      {status === 'closed' && <button type="button" className="b b1" onClick={open}>Open your cart</button>}
      {(end === 'late' || end === 'unknown') && status !== 'ready' && <button type="button" className="b b2" onClick={again}>Check again</button>}
      {id === null && <Link className="b b1" href="/#tools">Explore tools</Link>}
    </div></section>
  );
}
