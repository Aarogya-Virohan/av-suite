'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

/**
 * Asks before unsaved changes are lost: closing or reloading the tab (the
 * browser's own question), a link or Sign out inside the console, and the
 * browser's Back button. For Back an extra history entry stands in front of
 * the page while there are changes; it is stepped over once they are saved.
 */
export function useLeaveGuard(dirty: boolean) {
  const [asking, setAsking] = useState(false);
  const go = useRef<(() => void) | null>(null);
  const letThrough = useRef(false);
  const extraEntry = useRef(false);
  const onPopped = useRef<(() => void) | null>(null);

  useEffect(() => {
    if (!dirty) return;
    if (!extraEntry.current) {
      window.history.pushState(window.history.state, '', window.location.href);
      extraEntry.current = true;
    }
    const ask = (proceed: () => void) => {
      go.current = proceed;
      setAsking(true);
    };
    const onUnload = (e: BeforeUnloadEvent) => {
      if (!letThrough.current) e.preventDefault();
    };
    const onClick = (e: MouseEvent) => {
      if (letThrough.current || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const target = (e.target as Element | null)?.closest<HTMLElement>('a[href]:not([target="_blank"]), [aria-label="Sign out"]');
      if (!target) return;
      e.preventDefault();
      e.stopPropagation();
      ask(() => target.click());
    };
    window.addEventListener('beforeunload', onUnload);
    window.addEventListener('click', onClick, true);
    return () => {
      window.removeEventListener('beforeunload', onUnload);
      window.removeEventListener('click', onClick, true);
    };
  }, [dirty]);

  useEffect(() => {
    const onPop = () => {
      if (onPopped.current) {
        onPopped.current();
        onPopped.current = null;
        return;
      }
      if (!extraEntry.current || letThrough.current) return;
      extraEntry.current = false;
      if (!dirty) return window.history.back();
      window.history.pushState(window.history.state, '', window.location.href);
      extraEntry.current = true;
      go.current = () => window.history.go(-2);
      setAsking(true);
    };
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, [dirty]);

  const stay = useCallback(() => {
    go.current = null;
    setAsking(false);
  }, []);

  const leave = useCallback(() => {
    letThrough.current = true;
    setAsking(false);
    go.current?.();
  }, []);

  /** Before the page itself moves on (after a create or a delete): no question, and the extra entry is gone. */
  const release = useCallback(async () => {
    letThrough.current = true;
    if (!extraEntry.current) return;
    extraEntry.current = false;
    await new Promise<void>((resolve) => {
      onPopped.current = resolve;
      window.history.back();
    });
  }, []);

  return { asking, stay, leave, release };
}
