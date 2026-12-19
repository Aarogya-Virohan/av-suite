'use client';

import { useEffect, useState } from 'react';
import { DEFAULT_LANG, WHATSAPP_AREAS, loadTexts, supportedLang, useI18nRevision, loadRegistry } from './index';

/**
 * The language of a WhatsApp text the clinic sends: the patient's saved
 * language when its texts can be loaded, else English. ``ready`` is true once
 * that is known, so the message is never built in the wrong language.
 * Staff screens stay in English; only the text for the patient follows this.
 */
export function useMessageLanguage(code: string | null | undefined): { lang: string; ready: boolean } {
  useI18nRevision();
  const [state, setState] = useState<{ code: string | null | undefined; lang: string } | null>(null);

  useEffect(() => {
    let alive = true;
    (async () => {
      let lang = DEFAULT_LANG;
      if (code) {
        await loadRegistry();
        const offered = supportedLang(code);
        if (offered && offered !== DEFAULT_LANG && (await loadTexts(offered, WHATSAPP_AREAS))) lang = offered;
      }
      if (alive) setState({ code, lang });
    })();
    return () => {
      alive = false;
    };
  }, [code]);

  const ready = state !== null && state.code === code;
  return { lang: ready ? state.lang : DEFAULT_LANG, ready };
}
