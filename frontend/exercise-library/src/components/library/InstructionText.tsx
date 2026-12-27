import React from "react";
import { instructionPoints } from "@/lib/instruction-points";
import { cn } from "@/lib/utils";

interface InstructionTextProps {
  text: string;
  className?: string;
}

/** An exercise's instructions, always shown in full: sentence by sentence as
 *  bullets when there are two or more (EL-D-025). */
export function InstructionText({ text, className }: InstructionTextProps) {
  if (!text) return null;
  const points = instructionPoints(text);
  if (points.length > 1) {
    return (
      <ul
        className={cn(
          "mt-1 list-disc space-y-0.5 pl-4 text-[13px] leading-relaxed text-ink-2 marker:text-ink-2 [overflow-wrap:anywhere]",
          className
        )}
      >
        {points.map((point, i) => (
          <li key={i}>{point}</li>
        ))}
      </ul>
    );
  }
  // As written: a clinic's own text can have its own list marks and line breaks.
  return (
    <p
      className={cn(
        "mt-1 whitespace-pre-line text-[13px] leading-relaxed text-ink-2 [overflow-wrap:anywhere]",
        className
      )}
    >
      {text}
    </p>
  );
}
