"use client";

import React, { useEffect, useRef } from "react";
import { X } from "lucide-react";
import { cn } from "@/lib/utils";

/**
 * The frame of the saved-list dialogs, in the look of the Ready lists dialog.
 * `onClose` is for X and Escape, `onOutside` for a click beside the dialog.
 */
export function ListDialog({
  title,
  className,
  onClose,
  onOutside,
  children,
}: {
  title: string;
  className: string;
  onClose: () => void;
  onOutside: () => void;
  children: React.ReactNode;
}) {
  const onCloseRef = useRef(onClose);
  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onCloseRef.current();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Keyboard focus moves into the dialog, unless a field in it already took it.
  const dialogRef = useRef<HTMLDivElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!dialogRef.current?.contains(document.activeElement)) closeRef.current?.focus();
  }, []);

  const titleId = React.useId();

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/40 p-0 sm:items-center sm:p-4"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onOutside();
      }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className={cn("flex w-full flex-col rounded-t-2xl border border-line bg-canvas shadow-card sm:rounded-2xl", className)}
      >
        <div className="flex items-center gap-2 border-b border-line bg-card p-3 sm:rounded-t-2xl">
          <h2 id={titleId} className="min-w-0 flex-1 break-words px-1 font-display text-base font-bold text-ink">
            {title}
          </h2>
          <button
            ref={closeRef}
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="grid h-10 w-10 shrink-0 cursor-pointer place-items-center rounded-[10px] text-ink-2 hover:bg-grove-wash focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-grove/25"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}
