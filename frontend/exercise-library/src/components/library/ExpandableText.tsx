import React, { useState } from "react";
import { cn } from "@/lib/utils";

interface ExpandableTextProps {
  text: string;
  /** Start with the whole text showing (used by tests). */
  defaultExpanded?: boolean;
  className?: string;
}

/** A short text cut to two lines. Tap it to read all of it, tap again to fold it. */
export function ExpandableText({ text, defaultExpanded = false, className }: ExpandableTextProps) {
  const [expanded, setExpanded] = useState(defaultExpanded);
  if (!text) return null;
  return (
    <button
      type="button"
      aria-expanded={expanded}
      onClick={() => setExpanded((open) => !open)}
      className={cn(
        "mt-1 block min-h-10 w-full cursor-pointer rounded-md text-left text-[13px] leading-relaxed text-ink-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-grove/25",
        !expanded && "line-clamp-2",
        className
      )}
    >
      {text}
    </button>
  );
}
