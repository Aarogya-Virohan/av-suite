"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, ChevronRight, ListChecks, Loader2, Search, X } from "lucide-react";
import type { PrescriptionItem } from "@/types/exercise";
import {
  fetchConditionList,
  fetchConditionLists,
  mapBackendExerciseToFrontend,
  type ConditionList,
  type ConditionListSummary,
  type ConditionPhase,
} from "@/lib/api";
import { displayTitle } from "@/lib/displayTitle";
import { isInClinic } from "@/lib/rx-parts";
import { cn } from "@/lib/utils";

interface ReadyListsPanelProps {
  /** Fill a new prescription (EL-D-021). False: the user chose to keep what is on screen. */
  onUse: (items: PrescriptionItem[], name: string) => boolean;
}

/** Conditions whose name has every word of the search, by specialty, in the order of the API. */
export function groupConditions(
  conditions: ConditionListSummary[],
  search: string
): { specialty: string; conditions: ConditionListSummary[] }[] {
  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  const groups = new Map<string, ConditionListSummary[]>();
  for (const c of conditions) {
    const name = c.name.toLowerCase();
    if (!words.every((w) => name.includes(w))) continue;
    groups.set(c.specialty, [...(groups.get(c.specialty) ?? []), c]);
  }
  return [...groups].map(([specialty, rows]) => ({ specialty, conditions: rows }));
}

/** The exercises of a phase as prescription rows. The side is never filled in. */
export function phaseItems(phase: ConditionPhase): PrescriptionItem[] {
  return phase.items.flatMap((it) =>
    it.exercise
      ? [
          {
            exercise: mapBackendExerciseToFrontend(it.exercise),
            sets: it.sets,
            reps: it.reps,
            hold: it.hold,
            frequency: it.frequency,
            note: it.note ?? undefined,
          },
        ]
      : []
  );
}

const count = (n: number, one: string) => `${n} ${n === 1 ? one : `${one}s`}`;

export function doseText(item: PrescriptionItem): string {
  return [
    `${count(item.sets, "set")} × ${count(item.reps, "rep")}`,
    item.hold > 0 ? `hold ${item.hold} s` : "",
    item.frequency,
  ]
    .filter(Boolean)
    .join(" · ");
}

const heading = "text-[11px] font-bold uppercase tracking-wide";
const badge = "rounded-md bg-info-wash px-1.5 py-0.5 text-[11px] font-bold uppercase tracking-wide text-info";

/** A text, or a list when it has more than one line. */
function Points({ text }: { text: string }) {
  const lines = text.split("\n").filter((l) => l.trim());
  if (lines.length < 2) return <p>{lines[0]}</p>;
  return (
    <ul className="list-disc space-y-0.5 pl-4">
      {lines.map((line, i) => (
        <li key={i}>{line}</li>
      ))}
    </ul>
  );
}

/** One condition: red flags first, then the phases and the exercises of the chosen one. */
export function ConditionView({
  condition,
  phase,
  onPhase,
}: {
  condition: ConditionList;
  phase: ConditionPhase;
  onPhase: (order: number) => void;
}) {
  const items = phaseItems(phase);
  const details = [
    ["Goals", phase.goals],
    ["Precautions", phase.precautions],
    ["Start when", phase.start_when],
    ["Move on when", phase.move_on_when],
  ].filter((d): d is [string, string] => !!d[1]);

  return (
    <div className="space-y-4 break-words text-[13px] leading-relaxed text-ink">
      {condition.red_flags && (
        <section aria-label="Red flags" className="rounded-xl bg-danger-wash p-3">
          <h3 className={`mb-1 text-danger ${heading}`}>Red flags</h3>
          <Points text={condition.red_flags} />
        </section>
      )}
      {condition.summary && <Points text={condition.summary} />}

      <div role="radiogroup" aria-label="Phase" className="flex flex-wrap gap-2">
        {condition.phases.map((p) => {
          const on = p.order === phase.order;
          return (
            <button
              key={p.order}
              type="button"
              role="radio"
              aria-checked={on}
              onClick={() => onPhase(p.order)}
              className={cn(
                "min-h-10 max-w-full cursor-pointer rounded-[10px] border px-3 py-1.5 text-left text-sm font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-grove/25",
                on ? "border-grove bg-grove text-white" : "border-line bg-card text-ink hover:border-grove/40"
              )}
            >
              {p.name}
              {p.timing && (
                <span className={cn("block text-xs font-medium", on ? "text-white" : "text-muted-foreground")}>
                  {p.timing}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {details.length > 0 && (
        <dl className="grid gap-3 sm:grid-cols-2">
          {details.map(([label, text]) => (
            <div key={label}>
              <dt className={`mb-0.5 text-muted-foreground ${heading}`}>{label}</dt>
              <dd>
                <Points text={text} />
              </dd>
            </div>
          ))}
        </dl>
      )}

      <section aria-label="Exercises">
        <h3 className={`mb-1.5 text-muted-foreground ${heading}`}>Exercises ({items.length})</h3>
        <ol className="divide-y divide-line-soft rounded-xl border border-line bg-card">
          {items.map((item, i) => (
            <li key={item.exercise.id} className="flex gap-2.5 px-3 py-2.5">
              <span className="w-5 shrink-0 text-right text-xs font-bold leading-5 text-muted-foreground">{i + 1}</span>
              <div className="min-w-0 flex-1">
                <p className="font-semibold">{displayTitle(item.exercise.name)}</p>
                <p className="text-xs font-medium text-muted-foreground">
                  {isInClinic(item) ? <span className={badge}>In clinic</span> : doseText(item)}
                  {item.exercise.rxMode === "CAREGIVER" && <span className={`ml-2 ${badge}`}>Caregiver-assisted</span>}
                </p>
                {item.note && <p className="text-xs text-ink-2">{item.note}</p>}
              </div>
            </li>
          ))}
          {items.length === 0 && (
            <li className="px-3 py-2.5 text-xs text-muted-foreground">No exercises in this phase.</li>
          )}
        </ol>
        {phase.left_out > 0 && (
          <p className="mt-1.5 text-xs text-muted-foreground">
            {count(phase.left_out, "exercise")} of this phase {phase.left_out === 1 ? "is" : "are"} no longer in the
            library.
          </p>
        )}
      </section>

      {condition.sources.length > 0 && (
        <section aria-label="Sources" className="text-xs text-muted-foreground">
          <h3 className={`mb-1 ${heading}`}>Sources</h3>
          <ul className="space-y-0.5">
            {condition.sources.map((s, i) => (
              <li key={i}>
                {s.url ? (
                  <a href={s.url} target="_blank" rel="noopener noreferrer" className="font-semibold text-grove underline">
                    {s.title}
                  </a>
                ) : (
                  s.title
                )}
                {[s.organisation, s.year].filter(Boolean).map((v) => `, ${v}`)}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function ReadyListsDialog({
  conditions,
  onUse,
  onClose,
}: {
  conditions: ConditionListSummary[];
  onUse: ReadyListsPanelProps["onUse"];
  onClose: () => void;
}) {
  const [search, setSearch] = useState("");
  const [openKey, setOpenKey] = useState<string | null>(null);
  const [condition, setCondition] = useState<ConditionList | null>(null);
  const [phaseOrder, setPhaseOrder] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const onCloseRef = useRef(onClose);
  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onCloseRef.current();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (!openKey) return;
    let active = true;
    fetchConditionList(openKey)
      .then((c) => active && setCondition(c))
      .catch((err) => active && setError(err instanceof Error ? err.message : "Could not load this list."));
    return () => {
      active = false;
    };
  }, [openKey, attempt]);

  const show = (key: string | null) => {
    setCondition(null);
    setPhaseOrder(null);
    setError(null);
    setOpenKey(key);
  };

  const groups = useMemo(() => groupConditions(conditions, search), [conditions, search]);
  const title = conditions.find((c) => c.key === openKey)?.name;
  const phase = condition?.phases.find((p) => p.order === phaseOrder) ?? condition?.phases[0];
  const items = phase ? phaseItems(phase) : [];

  const use = () => {
    if (condition && phase && onUse(items, `${condition.name}, ${phase.name}`)) onClose();
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/40 p-0 sm:items-center sm:p-4"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="ready-lists-title"
        className="flex h-[92vh] w-full max-w-2xl flex-col rounded-t-2xl border border-line bg-canvas shadow-card sm:h-[80vh] sm:rounded-2xl"
      >
        <div className="flex items-center gap-2 border-b border-line bg-card p-3 sm:rounded-t-2xl">
          {openKey && (
            <button
              type="button"
              onClick={() => show(null)}
              aria-label="Back to all lists"
              className="grid h-10 w-10 shrink-0 cursor-pointer place-items-center rounded-[10px] text-ink-2 hover:bg-grove-wash focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-grove/25"
            >
              <ArrowLeft className="h-4 w-4" />
            </button>
          )}
          <h2 id="ready-lists-title" className="min-w-0 flex-1 break-words px-1 font-display text-base font-bold text-ink">
            {title ?? "Ready lists"}
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="grid h-10 w-10 shrink-0 cursor-pointer place-items-center rounded-[10px] text-ink-2 hover:bg-grove-wash focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-grove/25"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {!openKey && (
          <div className="relative shrink-0 p-3 pb-0 sm:px-4">
            <Search className="pointer-events-none absolute left-6 top-6 h-4 w-4 text-muted-foreground sm:left-7" />
            <input
              autoFocus
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              aria-label="Search conditions"
              placeholder="Search conditions, e.g. frozen shoulder"
              className="h-10 w-full rounded-[10px] border border-line bg-card pl-9 pr-3 text-sm text-ink placeholder:text-[#8a8fa6] focus:border-grove focus:outline-none focus:ring-2 focus:ring-grove/15"
            />
          </div>
        )}

        {/* Its own scroll position for the list and for each condition. */}
        <div key={openKey ?? ""} className="min-h-0 flex-1 overflow-y-auto overscroll-contain p-3 sm:p-4">
          {!openKey ? (
            <div className="space-y-4">
              {groups.map((g) => (
                <section key={g.specialty} aria-label={g.specialty}>
                  <h3 className={`mb-1.5 text-muted-foreground ${heading}`}>{g.specialty}</h3>
                  <ul className="divide-y divide-line-soft overflow-hidden rounded-xl border border-line bg-card">
                    {g.conditions.map((c) => (
                      <li key={c.key}>
                        <button
                          type="button"
                          onClick={() => show(c.key)}
                          className="flex min-h-11 w-full cursor-pointer items-center gap-3 px-3 py-2.5 text-left hover:bg-grove-wash focus-visible:bg-grove-wash focus-visible:outline-none"
                        >
                          <span className="min-w-0 flex-1 break-words text-sm font-semibold text-ink">{c.name}</span>
                          <span className="shrink-0 text-xs font-medium text-muted-foreground">
                            {count(c.phases.length, "phase")}
                          </span>
                          <ChevronRight className="h-4 w-4 shrink-0 text-muted-foreground" />
                        </button>
                      </li>
                    ))}
                  </ul>
                </section>
              ))}
              {groups.length === 0 && (
                <p className="p-4 text-center text-sm text-muted-foreground">No condition matches your search.</p>
              )}
            </div>
          ) : error ? (
            <div className="p-4 text-center">
              <p role="alert" className="text-sm text-ink-2">
                {error}
              </p>
              <button
                type="button"
                onClick={() => {
                  setError(null);
                  setAttempt((n) => n + 1);
                }}
                className="mt-3 h-10 cursor-pointer rounded-[10px] border border-line bg-card px-4 text-sm font-semibold text-ink hover:border-grove/40"
              >
                Try again
              </button>
            </div>
          ) : condition && phase ? (
            <ConditionView condition={condition} phase={phase} onPhase={setPhaseOrder} />
          ) : (
            <p className="flex items-center justify-center gap-2 p-4 text-sm text-muted-foreground">
              <Loader2 className="h-4 w-4 animate-spin text-grove" />
              Loading...
            </p>
          )}
        </div>

        {condition && phase && (
          <div className="border-t border-line bg-card p-3 sm:rounded-b-2xl sm:px-4">
            <button
              type="button"
              onClick={use}
              disabled={items.length === 0}
              className="h-11 w-full cursor-pointer rounded-[10px] bg-grove text-sm font-semibold text-white shadow-primary hover:bg-grove-hover disabled:cursor-not-allowed disabled:opacity-50"
            >
              Use this list
            </button>
            <p className="mt-1.5 text-center text-xs text-muted-foreground">
              Starts a new prescription. You can change every dose before saving.
            </p>
          </div>
        )}
      </div>
    </div>
  );
}

/**
 * Ready lists by condition and phase. Shows nothing until there is at least
 * one list, so a clinic without lists, or a failed request, sees no change.
 */
export function ReadyListsPanel({ onUse }: ReadyListsPanelProps) {
  const [conditions, setConditions] = useState<ConditionListSummary[]>([]);
  const [open, setOpen] = useState(false);
  const buttonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    let active = true;
    fetchConditionLists()
      .then((rows) => active && setConditions(rows))
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  if (conditions.length === 0) return null;

  return (
    <div className="min-w-0 flex-1">
      <button
        ref={buttonRef}
        type="button"
        onClick={() => setOpen(true)}
        aria-haspopup="dialog"
        className="flex min-h-11 w-full cursor-pointer items-center gap-2 rounded-xl border border-line bg-card px-3 py-2.5 text-left text-sm font-semibold text-ink hover:border-grove/40"
      >
        <ListChecks className="h-4 w-4 shrink-0 text-logo-teal-ink" />
        <span className="flex-1 whitespace-nowrap">Ready lists</span>
        <span className="hidden text-xs font-semibold text-grove sm:inline">Open</span>
      </button>
      {open && (
        <ReadyListsDialog
          conditions={conditions}
          onUse={onUse}
          onClose={() => {
            setOpen(false);
            buttonRef.current?.focus();
          }}
        />
      )}
    </div>
  );
}
