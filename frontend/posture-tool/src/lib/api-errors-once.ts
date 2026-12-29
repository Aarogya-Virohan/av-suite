/**
 * One save, one record (BT-B5, BT-B6). Same content in crm
 * (lib/api-client-once.ts) and in exercise-library, posture-tool and
 * psychosocial (lib/api-errors-once.ts); keep the copies identical.
 *
 * - An identical write that is still running is joined, not sent again (double click).
 * - A new record is sent with a random Idempotency-Key. When no answer came
 *   back, the key is kept and goes out again with the next save to the same
 *   address, so the server can tell a repeated save from a new one
 *   (backend/app/middleware/save_once.py).
 *
 * Everything lives in memory of this tab only, for one signed-in person.
 */

export const IDEMPOTENCY_HEADER = 'Idempotency-Key';
/** 409 from the server: the first save is still running, so its key stays in use. */
export const STILL_SAVING_CODE = 'STILL_SAVING';

const ID = '[0-9a-fA-F-]{32,36}';
/** The routes that create a record; the same list as RULES on the server. */
const CREATES = new RegExp(
  `^/(?:payments|invoices/${ID}/payments|invoices|packages|patients/${ID}/packages|patients|leads|leads/${ID}/convert` +
    `|appointments|treatments|assessments|settings/fee-items|prescriptions` +
    `|psychosocial/assignments/${ID}/share|psychosocial/sessions/${ID}/referral-actions` +
    `|psychosocial/settings/referral-contacts|posture/report|booking/request)$`,
);

interface Unanswered {
  path: string;
  body: string | null;
  key: string;
}

let person = '';
let unanswered: Unanswered[] = [];
const running = new Map<string, Promise<unknown>>();

/** Sign-out, or another person in this tab: nothing of the last one is used. */
export function forgetSaves(): void {
  unanswered = [];
}

/** The user id in a token (or "Bearer <token>"); '' for a public page. */
export function tokenPerson(token: string | null | undefined): string {
  try {
    const part = (token ?? '').split('.')[1];
    const claims = JSON.parse(atob(part.replace(/-/g, '+').replace(/_/g, '/'))) as { sub?: unknown; clinic_id?: unknown };
    return typeof claims.sub === 'string' ? `${claims.sub}/${String(claims.clinic_id ?? '')}` : '';
  } catch {
    return '';
  }
}

function newKey(): string {
  // randomUUID exists only on https and localhost.
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('');
}

export interface Save {
  key: string;
  /** Call when no answer came, or one that does not say whether it was saved. After any other answer the key is done. */
  lost: () => void;
}

/**
 * The key for this save, or null when the address does not create a record.
 * `body` is the text that is sent, or null for a form with files.
 */
export function startSave(method: string, path: string, body: string | null, token?: string | null): Save | null {
  if (method.toUpperCase() !== 'POST' || !CREATES.test(path.split('?')[0])) return null;
  const who = tokenPerson(token);
  if (who !== person) {
    person = who;
    forgetSaves();
  }
  const same = unanswered.filter((u) => u.path === path);
  const used = same.find((u) => u.body === body) ?? same[same.length - 1];
  // Taken out while it runs, so that a different save at the same time gets its own key.
  if (used) unanswered = unanswered.filter((u) => u !== used);
  const key = used?.key ?? newKey();
  return {
    key,
    lost: () => {
      if (who === person) unanswered.push({ path, body, key });
    },
  };
}

/** 5xx: the server, or the proxy in front of it, stopped; the record may be saved all the same. */
export function answerIsUnclear(status: number | undefined, code?: string | null): boolean {
  return status === undefined || status === 0 || status >= 500 || (status === 409 && code === STILL_SAVING_CODE);
}

/** The same question for a fetch answer; its body can still be read afterwards. */
export async function answerLeavesOpen(answer: Response): Promise<boolean> {
  if (answer.status !== 409) return answerIsUnclear(answer.status);
  try {
    const body = (await answer.clone().json()) as { detail?: { code?: string } } | null;
    return answerIsUnclear(409, body?.detail?.code);
  } catch {
    return false;
  }
}

/**
 * Runs a write, or joins the identical one that is still running. Reads and
 * forms with files (body null) are always sent.
 */
export function joinSame<T>(method: string, path: string, body: string | null, token: string | null | undefined, run: () => Promise<T>): Promise<T> {
  if (/^(GET|HEAD|OPTIONS)$/i.test(method) || body === null) return run();
  const id = [method.toUpperCase(), path, token ?? '', body].join('\n');
  const first = running.get(id);
  if (first) return first as Promise<T>;
  const mine = run().finally(() => {
    if (running.get(id) === mine) running.delete(id);
  });
  running.set(id, mine);
  return mine;
}
