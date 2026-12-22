'use client';

import { useEffect, useState } from 'react';
import type { SiteItem } from '../../lib/store-types';

const STORAGE_KEY = 'av-store-banner';

/** One small strip above the header. Closing it lasts until the banner changes. */
export function Banner({ item }: { item: SiteItem }) {
  const id = `${item.title}|${item.text ?? ''}|${item.url ?? ''}`;
  const [closed, setClosed] = useState(false);
  useEffect(() => {
    try { setClosed(localStorage.getItem(STORAGE_KEY) === id); } catch { /* storage can be blocked */ }
  }, [id]);
  function close() {
    setClosed(true);
    try { localStorage.setItem(STORAGE_KEY, id); } catch { /* same as above */ }
  }
  return (
    <aside className="w strip" aria-label="Notice" hidden={closed}>
      <p><b>{item.title}</b>{item.text && ` ${item.text}`}{item.url && <> <a href={item.url} rel="noopener noreferrer">{item.buttonLabel ?? 'Read more'}</a></>}</p>
      <button type="button" onClick={close}>Close</button>
    </aside>
  );
}
