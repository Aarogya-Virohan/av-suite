import React from 'react';

/** A digit of the number font is about 0.62 times as wide as the letters are high. */
const DIGIT = 0.62;

/**
 * A large amount on a KpiCard that always fits. The letters get smaller only
 * when the amount is wider than the card, so 10,21,459.00 is not cut on a
 * tablet. The card needs `className="@container"`.
 */
export function FitAmount({ children }: { children: string }) {
  const perWidth = 100 / (Math.max(children.length, 1) * DIGIT);
  return (
    <span className="block whitespace-nowrap" style={{ fontSize: `clamp(14px, ${perWidth.toFixed(2)}cqw, 30px)` }}>
      {children}
    </span>
  );
}
