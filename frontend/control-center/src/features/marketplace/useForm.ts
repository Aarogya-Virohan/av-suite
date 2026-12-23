'use client';

import { useCallback, useState } from 'react';
import { serverErrors, type Errors } from './forms';

/**
 * Form state for the marketplace screens: values as typed, one message per
 * field, a general message, and how many uploads are running.
 */
export function useStoreForm<F extends object>(initial: () => F) {
  const [form, setForm] = useState<F>(initial);
  const [errors, setErrors] = useState<Errors>({});
  const [message, setMessage] = useState<string | null>(null);
  const [uploads, setUploads] = useState(0);

  /** Functional, so an upload that ends late never overwrites newer typing. */
  const update = useCallback(<K extends keyof F>(name: K, value: F[K] | ((old: F[K]) => F[K]), errorKey: string = String(name)) => {
    setForm((f) => ({ ...f, [name]: typeof value === 'function' ? (value as (old: F[K]) => F[K])(f[name]) : value }));
    setErrors((old) => Object.fromEntries(Object.entries(old).filter(([key]) => key !== errorKey && !key.startsWith(`${errorKey}.`))));
  }, []);

  /** Shows the messages; true when there are none. */
  const accept = (found: Errors): boolean => {
    setErrors(found);
    const ok = Object.keys(found).length === 0;
    setMessage(ok ? null : 'Not saved yet. Please check the marked fields.');
    return ok;
  };

  const showServerError = (error: unknown, known: readonly string[]) => {
    const { fields, general } = serverErrors(error, known);
    setErrors(fields);
    setMessage(general);
  };

  const onBusy = useCallback((by: 1 | -1) => setUploads((n) => n + by), []);

  return { form, errors, message, busy: uploads > 0, update, accept, showServerError, onBusy };
}
