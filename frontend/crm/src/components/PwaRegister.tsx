'use client';

import { useEffect } from 'react';
import { BASE_PATH } from '../lib/hub';
import { scopeFor } from '../lib/pwa';

/**
 * D-048: registers the CRM service worker (production builds only, https or
 * localhost). The worker caches static files and never API or patient data
 * (see public/sw.js). In development it is removed so stale files never hide a code change.
 */
export function PwaRegister() {
  useEffect(() => {
    if (!('serviceWorker' in navigator)) return;
    if (process.env.NODE_ENV !== 'production') {
      navigator.serviceWorker.getRegistrations().then((list) => list.forEach((r) => void r.unregister())).catch(() => undefined);
      return;
    }
    if (!window.isSecureContext) return;
    navigator.serviceWorker.register(`${BASE_PATH}/sw.js`, { scope: scopeFor(BASE_PATH) }).catch(() => {
      // Installing the app is a convenience; the CRM works the same without it.
    });
  }, []);
  return null;
}
