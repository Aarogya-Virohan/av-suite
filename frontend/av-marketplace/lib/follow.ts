// After Razorpay's answer: ask until the payment is confirmed, slower over time, with an end.
import { readStatus, type ApiAnswer, type PayApi, type Proof, type StatusAnswer } from './pay-api';
import { isRecord, text } from './values';

/** Seconds before each further question, about ten minutes in all. The API allows 20 confirms per clinic in 15 minutes. */
export const WAITS = [3, 5, 8, 12, 20, 30, 45, 60, 60, 60, 60, 60, 60, 60, 60];
/** How often a clinic asks the confirm route before it looks at its own subscriptions. */
export const CONFIRMS = 6;

export interface Clock { sleep: (seconds: number) => Promise<void>; alive: () => boolean }
export const pageClock = (alive: () => boolean): Clock => ({ alive, sleep: (seconds) => new Promise((resolve) => { setTimeout(resolve, seconds * 1000); }) });

/** `ask` returns null to be asked again. null = the end came first. */
async function keepAsking<T>(ask: (attempt: number) => Promise<T | null>, { sleep, alive }: Clock): Promise<T | null> {
  for (let attempt = 0; alive(); attempt += 1) {
    const found = await ask(attempt);
    if (found !== null || attempt >= WAITS.length) return found;
    await sleep(WAITS[attempt]);
  }
  return null;
}

/** 'late' = not confirmed in time. 'unknown' = there is no such checkout. */
export type NewClinicEnd = 'settled' | 'late' | 'unknown';

export async function followNewClinic(api: PayApi, id: string, proof: Proof | null, show: (status: StatusAnswer) => void, clock: Clock): Promise<NewClinicEnd> {
  const ask = async (withProof: Proof | null): Promise<NewClinicEnd | 'mail' | null> => {
    const answer = await (withProof ? api.newConfirm(id, withProof) : api.newStatus(id));
    if (!clock.alive()) return 'late';
    if (answer.status === 404) return 'unknown';
    const status = readStatus(answer);
    if (!status) return null;
    show(status);
    if (status.status === 'received' || status.status === 'closed') return 'settled';
    if (status.status !== 'ready') return null;
    return status.mail?.state === 'sending' || status.mail?.state === 'not_sent' ? 'mail' : 'settled';
  };
  const end = await keepAsking((attempt) => ask(attempt === 0 ? proof : null), clock);
  if (end !== 'mail') return end ?? 'late';
  // The account is there and its mail is on its way: ask again soon, then slower.
  await clock.sleep(WAITS[0]);
  await keepAsking(async () => { const next = await ask(null); return next === 'mail' ? null : next; }, clock);
  return 'settled';
}

export type ClinicEnd = { kind: 'done'; status: 'ready' | 'received' | 'closed'; message: string } | { kind: 'late' | 'signed-out' };

const READY = 'Payment received. Your tools are ready.';

/** A running subscription of exactly this purchase or more. */
function isRunning(mine: ApiAnswer, tools: string[]): boolean {
  const rows = isRecord(mine.data) && Array.isArray(mine.data.subscriptions) ? mine.data.subscriptions : [];
  return tools.length > 0 && rows.some((row) => {
    if (!isRecord(row) || row.status !== 'active' || !Array.isArray(row.tools)) return false;
    const held = row.tools.flatMap((tool) => (isRecord(tool) ? text(tool.id) ?? [] : []));
    return tools.every((tool) => held.includes(tool));
  });
}

/** Without a proof (after a reload) only /mine can be asked. */
export async function followClinic(api: PayApi, id: string, proof: Proof | null, tools: string[], clock: Clock): Promise<ClinicEnd> {
  let canConfirm = proof !== null;
  const end = await keepAsking<ClinicEnd>(async (attempt) => {
    if (canConfirm && attempt < CONFIRMS) {
      const answer = await api.clinicConfirm(id, proof);
      const status = readStatus(answer);
      if (status && (status.status === 'ready' || status.status === 'received' || status.status === 'closed')) return { kind: 'done', status: status.status, message: status.message };
      if (answer.status === 401) return { kind: 'signed-out' };
      // The same proof gets the same answer; access follows by itself.
      if (answer.status === 400 || answer.status === 404 || answer.status === 422) canConfirm = false;
      else return null;
    }
    const mine = await api.mine();
    if (mine.status === 401) return { kind: 'signed-out' };
    return mine.status === 200 && isRunning(mine, tools) ? { kind: 'done', status: 'ready', message: READY } : null;
  }, clock);
  return end ?? { kind: 'late' };
}
