/**
 * BT-B8: asks for the password on the open page when the session has ended.
 * AuthGuard registers the question (a dialog) while a page is open; api-client
 * asks it and then sends the failed request again.
 */

/** Resolves to true when the same person is signed in again. */
type ReauthHandler = () => Promise<boolean>;

let handler: ReauthHandler | null = null;
let running: Promise<boolean> | null = null;

export function setReauthHandler(next: ReauthHandler | null): void {
  handler = next;
}

export function canReauthenticate(): boolean {
  return handler !== null;
}

/** Several requests can fail together: one question for all of them. */
export function reauthenticate(): Promise<boolean> {
  if (!handler) return Promise.resolve(false);
  running ??= handler().finally(() => {
    running = null;
  });
  return running;
}
