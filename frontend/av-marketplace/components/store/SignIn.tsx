'use client';

import { useRouter } from 'next/navigation';
import { useState, type FormEvent } from 'react';
import { signInApi, type ClinicOption, type SignInStep } from '../../lib/sign-in';
import { useCart } from './Cart';

const api = signInApi(process.env.NEXT_PUBLIC_API_URL);

type Screen =
  | { name: 'password' }
  | { name: 'code'; challenge: string; recovery: boolean }
  | { name: 'clinics'; clinics: ClinicOption[]; challenge: string | null }
  | { name: 'crm'; reason: 'password' | 'two-step' };

const CRM_TEXT = {
  password: 'Please choose your own password in the CRM first. Then sign in here again.',
  'two-step': 'Your clinic uses two-step sign-in. Please set it up in the CRM first. Then sign in here again.',
};

/** `toCart` = the visitor came from the cart and goes back to it. */
export function SignIn({ crmUrl, toCart }: { crmUrl: string | null; toCart: boolean }) {
  const router = useRouter();
  const { open: openCart } = useCart();
  const [screen, setScreen] = useState<Screen>({ name: 'password' });
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [message, setMessage] = useState('');
  const [pending, setPending] = useState(false);

  function startOver(words = '') {
    setScreen({ name: 'password' });
    setPassword('');
    setCode('');
    setMessage(words);
  }

  async function run(ask: Promise<SignInStep>) {
    setPending(true);
    setMessage('');
    let step: SignInStep | null = await ask;
    if (step.kind === 'token') {
      step = await api.open(step.token);
      if (step === null) {
        // The button stays off until the next page is there.
        router.replace(toCart ? '/' : '/account');
        if (toCart) openCart();
        return;
      }
    }
    setPending(false);
    setCode('');
    switch (step.kind) {
      case 'code': setScreen({ name: 'code', challenge: step.challenge, recovery: false }); break;
      case 'clinics': setScreen({ name: 'clinics', clinics: step.clinics, challenge: step.challenge }); break;
      case 'crm': setPassword(''); setScreen({ name: 'crm', reason: step.reason }); break;
      case 'again': startOver('Please sign in again.'); break;
      case 'message': setMessage(step.text); break;
    }
  }

  const submitPassword = (event: FormEvent) => { event.preventDefault(); void run(api.password(email, password)); };
  const back = <button type="button" className="b b2" disabled={pending} onClick={() => startOver()}>Use a different account</button>;

  return (
    <section className="ah si"><div className="w">
      <div className="si-text"><h1>Sign in</h1><p className="lead">{toCart ? 'Use your AV Suite account. Then you are back in your cart.' : 'Use your AV Suite account to see your tools.'}</p></div>
      <div className="pn">
        {screen.name === 'password' && (
          <form onSubmit={submitPassword}>
            <label>Email<input type="email" autoComplete="username" required value={email} onChange={(event) => setEmail(event.target.value)} /></label>
            <label>Password<input type="password" autoComplete="current-password" required value={password} onChange={(event) => setPassword(event.target.value)} /></label>
            <button className="b b1" disabled={pending}>{pending ? 'Signing in' : 'Sign in'}</button>
          </form>
        )}
        {screen.name === 'code' && (
          <form onSubmit={(event) => { event.preventDefault(); void run(api.code(screen.challenge, code, screen.recovery)); }}>
            <h2>{screen.recovery ? 'Enter a recovery code' : 'Enter your code'}</h2>
            <p>{screen.recovery ? 'Use one of the recovery codes you saved. Each code works once.' : 'Open your authenticator app and enter the 6-digit code for AV Suite.'}</p>
            {screen.recovery
              ? <label key="recovery">Recovery code<input autoComplete="off" autoFocus required minLength={10} maxLength={20} value={code} onChange={(event) => setCode(event.target.value.toUpperCase())} /></label>
              : <label key="code">Code<input inputMode="numeric" autoComplete="one-time-code" autoFocus required pattern="[0-9]{6}" title="6 digits" value={code} onChange={(event) => setCode(event.target.value.replace(/\D/g, '').slice(0, 6))} /></label>}
            <button className="b b1" disabled={pending}>Continue</button>
            <button type="button" className="b b2" disabled={pending} onClick={() => { setCode(''); setMessage(''); setScreen({ ...screen, recovery: !screen.recovery }); }}>{screen.recovery ? 'Use a code from the app' : 'Use a recovery code'}</button>
            {back}
          </form>
        )}
        {screen.name === 'clinics' && (
          <div className="si-list">
            <h2>Choose a clinic</h2>
            <p>This account belongs to more than one clinic.</p>
            {screen.clinics.map(({ clinicId, name }) => (
              <button type="button" className="b b1" key={clinicId} disabled={pending} onClick={() => void run(screen.challenge ? api.clinic(screen.challenge, clinicId) : api.password(email, password, clinicId))}>{name}</button>
            ))}
            {back}
          </div>
        )}
        {screen.name === 'crm' && (
          <div className="si-list">
            <h2>One step in the CRM</h2>
            <p>{CRM_TEXT[screen.reason]}</p>
            {crmUrl && <a className="b b1" href={crmUrl} rel="noopener noreferrer">Open the CRM</a>}
            {back}
          </div>
        )}
        <p role="status" className="si-note">{message}</p>
      </div>
    </div></section>
  );
}
