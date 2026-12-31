import React from "react";
import { Plus } from "lucide-react";
import { cn } from "@/lib/utils";

const norm = (s: string) => s.toLowerCase().replace(/\s+/g, " ").trim();

/** True if `text` already contains `phrase` (ignoring case and spacing). */
export function hasPhrase(text: string, phrase: string): boolean {
  return norm(text).includes(norm(phrase));
}

/**
 * Append a phrase to free text with a separator, once, within maxLength.
 * Returns the text unchanged if it is already there or would not fit.
 */
export function addPhrase(text: string, phrase: string, separator: string, maxLength: number): string {
  if (hasPhrase(text, phrase)) return text;
  const base = text.replace(/[\s,;]+$/, "");
  const next = base ? `${base}${separator}${phrase}` : phrase;
  return next.length > maxLength ? text : next;
}

interface QuickPicksProps {
  label: string;
  options: string[];
  current: string;
  onPick: (phrase: string) => void;
  singleLine?: boolean;
  max?: number;
}

/**
 * Tap-to-add phrases (founders, 23 Oct: "tap and choose, multiple options,
 * that grow over time"). Options are what this clinic already wrote, most
 * used first; one already in the text is hidden. Typing stays possible.
 */
export function QuickPicks({ label, options, current, onPick, singleLine, max = 8 }: QuickPicksProps) {
  const shown = options.filter((o) => !hasPhrase(current, o)).slice(0, max);
  if (shown.length === 0) return null;

  return (
    <div
      role="group"
      aria-label={label}
      className={cn(
        "flex gap-1.5",
        singleLine ? "-mx-0.5 overflow-x-auto px-0.5 pb-0.5 [scrollbar-width:none]" : "@container flex-wrap"
      )}
    >
      {shown.map((phrase) => (
        <button
          key={phrase}
          type="button"
          onClick={() => onPick(phrase)}
          title={phrase}
          // Large text on a phone: the row is narrower than one phrase (15rem), which then takes
          // as many lines as it needs. At the normal text size no phone is that narrow.
          className="inline-flex h-10 max-w-[15rem] sm:h-7 shrink-0 cursor-pointer items-center gap-1 rounded-full border border-line bg-card px-2.5 text-xs font-medium text-ink-2 transition-colors hover:border-grove/40 hover:bg-grove-wash hover:text-grove focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-grove/25 @max-[15rem]:h-auto @max-[15rem]:min-h-10 @max-[15rem]:max-w-full @max-[15rem]:py-1.5 @max-[15rem]:text-left"
        >
          <Plus className="h-3 w-3 shrink-0" />
          <span className="truncate @max-[15rem]:whitespace-normal">{phrase}</span>
        </button>
      ))}
    </div>
  );
}
