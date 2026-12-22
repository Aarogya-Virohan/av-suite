export const NEWSLETTER_DONE = 'Thank you. You are on the list.';
export const NEWSLETTER_FAILED = 'That did not work, and nothing was saved. Please try again later.';

/** The browser calls the API directly, so the limits count per visitor. */
export async function subscribe(apiUrl: string | undefined, email: string, send: typeof fetch = fetch): Promise<string> {
  if (!apiUrl) return NEWSLETTER_FAILED;
  try {
    const response = await send(`${apiUrl.replace(/\/+$/, '')}/api/v1/marketplace/public/store/newsletter`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'omit',
      body: JSON.stringify({ email, consent: true }),
    });
    return response.ok ? NEWSLETTER_DONE : NEWSLETTER_FAILED;
  } catch {
    return NEWSLETTER_FAILED;
  }
}
