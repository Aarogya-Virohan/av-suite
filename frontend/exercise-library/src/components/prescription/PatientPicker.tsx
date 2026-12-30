"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { ChevronDown, Lock, Search, UserPlus, X } from "lucide-react";
import { Patient } from "@/types/exercise";
import { searchPatients } from "@/lib/api";
import {
  createPatientSearcher,
  INITIAL_SEARCH,
  isFresh,
  isShortNumber,
  keyAction,
  patientName,
  searchTerm,
  type SearchState,
} from "@/lib/patient-search";
import { displayPhone, initialsOf } from "@/lib/house-format";
import { cn } from "@/lib/utils";

type CaseId = (displayNumber: number | null | undefined) => string;

interface PatientPickerProps {
  /** The chosen patient, whole, so the name shows whatever the list holds. */
  chosen: Patient | null;
  onChange: (patient: Patient) => void;
  onAddNew: () => void;
  /** patients.view; undefined until it is known. */
  canView: boolean | undefined;
  /** patients.create: without it a new patient is not offered (LIVE-D27). */
  canAdd?: boolean;
  caseId: CaseId;
  /** Opened from the CRM patient page: this patient stays chosen (like Posture). */
  locked?: boolean;
}

const LABEL_ID = "rx-patient-label";
const LIST_ID = "patient-options";

/** Initials, name and Patient ID of the chosen patient. */
function Chosen({ patient, caseId }: { patient: Patient; caseId: CaseId }) {
  return (
    <>
      <span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-grove-wash text-[11px] font-bold text-grove">
        {initialsOf(patientName(patient))}
      </span>
      <span className="min-w-0 flex-1">
        <span className="block break-words font-semibold leading-tight text-ink">{patientName(patient)}</span>
        <span className="block text-xs leading-tight text-muted-foreground">{caseId(patient.display_number)}</span>
      </span>
    </>
  );
}

/**
 * Patient picker that searches the whole clinic on the server (EL-D-028): name,
 * phone or Patient ID. Nobody is chosen without a click, the arrows and Enter,
 * or Enter on the only match of typed text.
 */
export function PatientPicker({ chosen, onChange, onAddNew, canView, canAdd = true, caseId, locked }: PatientPickerProps) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);

  const closeToButton = useCallback(() => {
    flushSync(() => setOpen(false));
    buttonRef.current?.focus();
  }, []);

  useEffect(() => {
    if (!open) return;
    const outside = (e: MouseEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false);
    };
    const escape = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopPropagation();
      closeToButton();
    };
    document.addEventListener("mousedown", outside);
    window.addEventListener("keydown", escape, true);
    return () => {
      document.removeEventListener("mousedown", outside);
      window.removeEventListener("keydown", escape, true);
    };
  }, [open, closeToButton]);

  if (locked) {
    return (
      <div
        data-testid="patient-locked"
        className="flex min-h-11 w-full items-center gap-2 rounded-[10px] border border-line bg-card px-3 py-1 text-sm"
      >
        {chosen ? (
          <Chosen patient={chosen} caseId={caseId} />
        ) : (
          <span className="flex-1 text-muted-foreground">Loading patient...</span>
        )}
        <span
          className="inline-flex shrink-0 items-center gap-1 text-[11px] font-semibold text-muted-foreground"
          title="Opened from the patient's page in the CRM"
        >
          <Lock className="h-3 w-3" aria-hidden />
          From CRM
        </span>
      </div>
    );
  }

  return (
    <div
      ref={rootRef}
      className="relative"
      onBlur={(e) => {
        // No relatedTarget: the window lost focus (or nothing took it). Keep the typed text.
        const next = e.relatedTarget as Node | null;
        if (next && !rootRef.current?.contains(next)) setOpen(false);
      }}
    >
      {!open ? (
        <button
          ref={buttonRef}
          type="button"
          onClick={() => setOpen(true)}
          aria-haspopup="listbox"
          aria-labelledby={`${LABEL_ID} rx-patient-value`}
          className={cn(
            "flex min-h-11 w-full cursor-pointer items-center gap-2 rounded-[10px] border bg-card px-3 py-1 text-left text-sm transition-colors focus:border-grove focus:outline-none focus:ring-2 focus:ring-grove/15",
            chosen ? "border-line" : "border-dashed border-grove/40"
          )}
        >
          <span id="rx-patient-value" className="flex min-w-0 flex-1 items-center gap-2">
            {chosen ? (
              <Chosen patient={chosen} caseId={caseId} />
            ) : (
              <span className="flex-1 text-muted-foreground">Select patient…</span>
            )}
          </span>
          <ChevronDown className="h-4 w-4 shrink-0 text-muted-foreground" />
        </button>
      ) : (
        <SearchPanel
          canView={canView}
          canAdd={canAdd}
          caseId={caseId}
          chosenId={chosen?.id}
          onClose={closeToButton}
          onPick={(p) => {
            flushSync(() => onChange(p));
            closeToButton();
          }}
          onAddNew={() => {
            setOpen(false);
            onAddNew();
          }}
        />
      )}
    </div>
  );
}

/** The box and the floating list. Mounted only while open, so nothing is kept or requested while closed. */
function SearchPanel({
  canView,
  canAdd,
  caseId,
  chosenId,
  onClose,
  onPick,
  onAddNew,
}: {
  canView: boolean | undefined;
  canAdd: boolean;
  caseId: CaseId;
  chosenId?: string;
  onClose: () => void;
  onPick: (patient: Patient) => void;
  onAddNew: () => void;
}) {
  const [text, setText] = useState("");
  const [markedId, setMarkedId] = useState<string | null>(null);
  const [state, setState] = useState<SearchState>(INITIAL_SEARCH);
  const searcher = useRef<ReturnType<typeof createPatientSearcher> | null>(null);
  const textRef = useRef(text);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!canView) return;
    const s = createPatientSearcher(searchPatients, setState);
    searcher.current = s;
    s.type(textRef.current);
    return () => {
      s.stop();
      searcher.current = null;
    };
  }, [canView]);

  const fresh = isFresh(state, text);
  const marked = fresh && state.patients.some((p) => p.id === markedId) ? markedId : null;
  useEffect(() => {
    if (marked) document.getElementById(`patient-${marked}`)?.scrollIntoView?.({ block: "nearest" });
  }, [marked]);

  return (
    <>
      <div className="relative">
        <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#767b93]" />
        <input
          ref={inputRef}
          autoFocus
          role="combobox"
          aria-expanded
          aria-controls={LIST_ID}
          aria-autocomplete="list"
          aria-labelledby={LABEL_ID}
          aria-activedescendant={marked ? `patient-${marked}` : undefined}
          autoComplete="off"
          value={text}
          onChange={(e) => {
            textRef.current = e.target.value;
            setText(e.target.value);
            setMarkedId(null);
            searcher.current?.type(e.target.value);
          }}
          onKeyDown={(e) => {
            if (e.nativeEvent.isComposing) return;
            if (e.key === "ArrowDown" || e.key === "ArrowUp" || e.key === "Enter") e.preventDefault();
            const action = keyAction(e.key, state, text, markedId);
            if (action.type === "mark") setMarkedId(action.id);
            else if (action.type === "choose") onPick(action.patient);
            // Back to the button first, so the browser moves on from the field.
            else if (action.type === "leave") onClose();
          }}
          placeholder="Name, phone or Patient ID"
          className="h-11 w-full rounded-[10px] border border-grove bg-card pl-10 pr-10 text-sm text-ink outline-none ring-2 ring-grove/15"
        />
        <button
          type="button"
          onClick={onClose}
          aria-label="Close"
          className="absolute right-2 top-1/2 grid h-7 w-7 -translate-y-1/2 cursor-pointer place-items-center rounded-md text-muted-foreground hover:bg-muted"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="absolute inset-x-0 top-[calc(100%+6px)] z-30 overflow-hidden rounded-xl border border-line bg-card shadow-[0_18px_40px_-18px_rgba(11,18,56,0.35)]">
        <PatientResults
          state={state}
          text={text}
          canView={canView}
          markedId={marked}
          chosenId={chosenId}
          caseId={caseId}
          onPick={onPick}
          onRetry={() => {
            inputRef.current?.focus();
            searcher.current?.retry();
          }}
        />
        {canAdd && canView !== false && state.status !== "denied" && (
          <button
            type="button"
            onMouseDown={(e) => e.preventDefault()}
            onClick={onAddNew}
            className="flex w-full cursor-pointer items-center gap-2 border-t border-line px-3 py-2.5 text-sm font-semibold text-grove hover:bg-grove-wash"
          >
            <UserPlus className="h-4 w-4" />
            Add new patient
          </button>
        )}
      </div>
    </>
  );
}

/** Rows and the line under them, for every state of the search. */
export function PatientResults({
  state,
  text,
  canView,
  markedId,
  chosenId,
  caseId,
  onPick,
  onRetry,
}: {
  state: SearchState;
  text: string;
  canView: boolean | undefined;
  markedId: string | null;
  chosenId?: string;
  caseId: CaseId;
  onPick: (patient: Patient) => void;
  onRetry: () => void;
}) {
  const noAccess = canView === false || state.status === "denied";
  const fresh = !noAccess && isFresh(state, text);
  const failed = !noAccess && state.status === "error" && state.term === searchTerm(text);
  const rows = noAccess || failed ? [] : state.patients;

  return (
    <>
      <ul id={LIST_ID} role="listbox" aria-labelledby={LABEL_ID} className={cn("max-h-64 overflow-y-auto", !fresh && "opacity-50")}>
        {rows.map((p) => (
          <li
            key={p.id}
            id={`patient-${p.id}`}
            role="option"
            aria-selected={p.id === markedId}
            aria-disabled={!fresh}
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => fresh && onPick(p)}
            className={cn(
              "cursor-pointer px-3 py-2 text-sm hover:bg-muted",
              p.id === markedId && "bg-grove-wash hover:bg-grove-wash",
              p.id === chosenId ? "text-grove" : "text-ink"
            )}
          >
            <span className="block break-words font-semibold">{patientName(p)}</span>
            <span className="block break-words text-xs text-muted-foreground">
              {[displayPhone(p.phone), caseId(p.display_number)].filter(Boolean).join(" · ")}
            </span>
          </li>
        ))}
      </ul>
      <div role="status" className="text-sm text-muted-foreground [&>p]:px-3 [&>p]:py-2.5">
        {noAccess ? (
          <p>You do not have access to patients. Ask your admin.</p>
        ) : failed ? (
          <p className="flex flex-wrap items-center gap-2">
            <span>Could not load patients.</span>
            <button type="button" onClick={onRetry} className="min-h-10 cursor-pointer font-semibold text-grove">
              Try again
            </button>
          </p>
        ) : !fresh ? (
          <p>Searching…</p>
        ) : rows.length === 0 ? (
          <p>
            {state.term ? "No patient found." : "No patients yet."}
            {state.term && isShortNumber(text) ? " For a phone number, type at least 7 digits." : ""}
          </p>
        ) : state.total > rows.length ? (
          <p className="text-xs">
            Showing {rows.length} of {state.total}. Type to find others.
          </p>
        ) : null}
      </div>
    </>
  );
}
