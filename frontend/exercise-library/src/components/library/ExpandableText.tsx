import React, { useState } from "react";
import { instructionPoints } from "@/lib/instruction-points";
import { cn } from "@/lib/utils";

interface ExpandableTextProps {
  text: string;
  /** Start with the whole text showing (used by tests). */
  defaultExpanded?: boolean;
  className?: string;
}

/** A short text cut to two lines. Tap it to read all of it, sentence by sentence as
 *  bullets (EL-D-024), tap again to fold it. */
export function ExpandableText({ text, defaultExpanded = false, className }: ExpandableTextProps) {
  const [expanded, setExpanded] = useState(defaultExpanded);
  if (!text) return null;
  const points = expanded ? instructionPoints(text) : [];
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
      {/* Spans, because a list is not allowed inside a button. */}
      {points.length > 1
        ? points.map((point, i) => (
            <React.Fragment key={i}>
              {i > 0 && " "}
              <span className="relative block pl-3">
                <span aria-hidden="true" className="absolute left-0">
                  •
                </span>
                {point}
              </span>
            </React.Fragment>
          ))
        : text}
    </button>
  );
}
