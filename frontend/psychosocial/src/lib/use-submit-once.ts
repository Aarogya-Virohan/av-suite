import { useRef } from 'react';

type Mutate<V> = (variables: V, options: { onSettled: () => void }) => void;

/**
 * Sends a form once, however fast the button is pressed. A button that is
 * disabled while saving is not enough: the second press of a double click can
 * come before the page has drawn the disabled button.
 */
export function useSubmitOnce<V>(mutate: Mutate<V>): (variables: V) => void {
  const busy = useRef(false);
  return (variables: V) => {
    if (busy.current) return;
    busy.current = true;
    mutate(variables, {
      onSettled: () => {
        busy.current = false;
      },
    });
  };
}
