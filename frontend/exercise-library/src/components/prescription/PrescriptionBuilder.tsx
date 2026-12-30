"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { BookmarkPlus, ClipboardList, Download, FilePlus2, History, Loader2, MessageCircle, Save } from "lucide-react";
import { Patient, PrescriptionItem, SavedPrescription, PatientGender } from "@/types/exercise";
import {
  ApiError,
  createPrescription,
  downloadPrescriptionPDF,
  fetchNoteSuggestions,
  can,
  fetchPatient,
  fetchPrescriptions,
  type Me,
  type NoteSuggestions,
  mapBackendExerciseToFrontend,
  saveBlob,
  updatePrescription,
} from "@/lib/api";
import { toast } from "@/components/ui/toaster";
import { ExerciseRow } from "./ExerciseRow";
import { PatientPicker } from "./PatientPicker";
import { AddPatientForm } from "./AddPatientForm";
import { QuickPicks, addPhrase } from "./QuickPicks";
import { ReadyListsPanel } from "./ReadyListsPanel";
import { SavedListsPanel } from "./SavedListsPanel";
import { SaveListDialog } from "./SaveListDialog";
import { setUnsavedPrescription } from "@/lib/unsaved";
import { createHistoryLoader } from "@/lib/latest-history";
import { formatPatientNumber, patientName } from "@/lib/patient-search";
import { changeRefusal, refusalText } from "@/lib/rx-access";
import { DEFAULT_PHYSIO_NOTES, guidanceFor, isClinicOnly, itemsKey, splitParts, toPayload } from "@/lib/rx-parts";

interface PrescriptionBuilderProps {
  prescription: PrescriptionItem[];
  onChange: (item: PrescriptionItem) => void;
  onRemove: (id: string) => void;
  onReplace: (items: PrescriptionItem[]) => void;
  /** Tells the library which patient pictures to show (EL-7). */
  onPatientGender?: (gender: PatientGender | null) => void;
  /** The CRM patient this page was opened for (?patient_id=). Chosen and locked. */
  lockedPatientId?: string | null;
  /** The signed-in user: undefined while asked, null when it could not be read. */
  me?: Me | null;
}

const GUIDANCE_MAX = 2000;

const headerButton =
  "flex min-h-10 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg px-2 py-1.5 text-xs font-semibold text-ink-2 hover:bg-muted sm:min-h-0";

/** What was last saved, to tell "saved" from "changed since". */
interface SavedState {
  rxId: string;
  patientId: string;
  key: string;
}

const dateFmt = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "Asia/Kolkata",
});

function rxDate(iso: string): string {
  return dateFmt.format(new Date(iso));
}

export function PrescriptionBuilder({
  prescription,
  onChange,
  onRemove,
  onReplace,
  onPatientGender,
  lockedPatientId = null,
  me,
}: PrescriptionBuilderProps) {
  // The chosen patient, whole: the picker only ever holds one page of search results.
  const [patient, setPatient] = useState<Patient | null>(null);
  const patientId = patient?.id ?? "";
  const [showAddPatient, setShowAddPatient] = useState(false);
  // The patient could not be opened: the normal picker takes over.
  const [lockFailed, setLockFailed] = useState(false);
  const locked = !!lockedPatientId && !lockFailed;
  const [history, setHistory] = useState<SavedPrescription[] | null>(null);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [saveListOpen, setSaveListOpen] = useState(false);
  const saveListButton = useRef<HTMLButtonElement>(null);
  const [saved, setSaved] = useState<SavedState | null>(null);
  // The server refused a change of this one, although the page did not expect it.
  const [refusedRxId, setRefusedRxId] = useState<string | null>(null);
  const [busy, setBusy] = useState<"save" | "pdf" | "whatsapp" | null>(null);
  const [guidanceText, setGuidanceText] = useState(DEFAULT_PHYSIO_NOTES);
  // True once the doctor wrote in the field (or opened a text saved that way).
  const [guidanceTyped, setGuidanceTyped] = useState(false);
  const [suggestions, setSuggestions] = useState<NoteSuggestions>({ notes: [], guidance: [] });

  // If /auth/me could not be read, the search still runs and the server decides.
  const canViewPatients = me === undefined ? undefined : me === null || can(me, "patients.view");
  const caseId = useCallback(
    (n: number | null | undefined) => (me?.clinic ? formatPatientNumber(n, me.clinic.name, me.clinic.code) : ""),
    [me]
  );

  const patientGender = patient?.gender ?? null;
  useEffect(() => {
    onPatientGender?.(patientGender);
  }, [patientGender, onPatientGender]);

  const { home, clinic } = useMemo(() => splitParts(prescription), [prescription]);
  const clinicOnly = isClinicOnly(prescription);
  // What the field shows is what is saved (EL-D-020).
  const guidance = guidanceFor(prescription, guidanceText, guidanceTyped);
  const typeGuidance = (text: string) => {
    setGuidanceText(text);
    setGuidanceTyped(true);
  };

  const key = useMemo(() => itemsKey(prescription, guidance), [prescription, guidance]);
  const editingRxId = saved && saved.patientId === patientId ? saved.rxId : null;
  const isSaved = !!editingRxId && saved?.key === key;
  const editingRx = editingRxId ? history?.find((h) => h.id === editingRxId) : undefined;
  // LIVE-C3: said before the editing, not after it. Saving then makes a new prescription.
  const refusal =
    changeRefusal(me, editingRx) ?? (editingRxId && editingRxId === refusedRxId ? ("colleague" as const) : null);
  const canCreateRx = !me || can(me, "prescriptions.create");
  const saveAsNew = !!editingRxId && !!refusal;

  // Quick-pick phrases from this clinic's earlier prescriptions. Optional:
  // without them the fields still work as plain text.
  const loadSuggestions = useCallback(() => {
    fetchNoteSuggestions()
      .then(setSuggestions)
      .catch(() => setSuggestions({ notes: [], guidance: [] }));
  }, []);

  useEffect(() => {
    loadSuggestions();
  }, [loadSuggestions]);

  // History of the chosen patient.
  const [historyLoader] = useState(() => createHistoryLoader(fetchPrescriptions, setHistory));

  const selectPatient = useCallback(
    (next: Patient | null) => {
      setPatient(next);
      setHistory(null);
      setHistoryOpen(false);
      historyLoader.select(next?.id ?? "");
    },
    [historyLoader]
  );

  // Opened from the CRM patient page: that patient is loaded by id, chosen and locked.
  useEffect(() => {
    if (!lockedPatientId) return;
    let active = true;
    fetchPatient(lockedPatientId)
      .then((one) => {
        if (active) selectPatient(one);
      })
      .catch(() => {
        if (!active) return;
        setLockFailed(true);
        toast.error("This patient could not be opened. Please choose the patient below.");
      });
    return () => {
      active = false;
    };
  }, [lockedPatientId, selectPatient]);

  // The header asks before signing out while this is true.
  useEffect(() => {
    setUnsavedPrescription(prescription.length > 0 && !isSaved);
    return () => setUnsavedPrescription(false);
  }, [prescription.length, isSaved]);

  // Warn before leaving with unsaved work.
  useEffect(() => {
    if (prescription.length === 0 || isSaved) return;
    const handler = (e: BeforeUnloadEvent) => {
      e.preventDefault();
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [prescription.length, isSaved]);

  const openSaved = (rx: SavedPrescription) => {
    if (prescription.length > 0 && !isSaved) {
      const ok = window.confirm("Replace the exercises on screen with this saved prescription? Unsaved changes will be lost.");
      if (!ok) return;
    }
    const items: PrescriptionItem[] = [];
    let missing = 0;
    for (const it of rx.items) {
      if (!it.exercise) {
        missing++;
        continue;
      }
      items.push({
        exercise: mapBackendExerciseToFrontend(it.exercise),
        sets: it.sets,
        reps: it.reps,
        hold: it.hold,
        frequency: it.frequency,
        note: it.note ?? undefined,
        side: it.side ?? undefined,
      });
    }
    const savedGuidance = rx.physio_notes ?? "";
    onReplace(items);
    setGuidanceText(savedGuidance);
    // Guidance stored with in-clinic rows only was written by the doctor: keep it.
    setGuidanceTyped(isClinicOnly(items));
    setSaved({ rxId: rx.id, patientId: rx.patient_id, key: itemsKey(items, savedGuidance) });
    setHistoryOpen(false);
    if (missing) toast.error(`${missing} exercise(s) in this prescription no longer exist in the library.`);
  };

  const startNew = () => {
    if (prescription.length > 0 && !isSaved) {
      const ok = window.confirm("Clear the exercises on screen? Unsaved changes will be lost.");
      if (!ok) return;
    }
    setSaved(null);
    setGuidanceText(DEFAULT_PHYSIO_NOTES);
    setGuidanceTyped(false);
    onReplace([]);
  };

  /** A ready or saved list fills a NEW prescription (EL-D-021, EL-D-027): the link to a saved one
   * is dropped, so saving never overwrites it. False: the user said no. */
  const applyReadyList = (items: PrescriptionItem[], name: string): boolean => {
    if (prescription.length > 0 && !isSaved) {
      const ok = window.confirm(`Replace the exercises on screen with "${name}"? Unsaved changes will be lost.`);
      if (!ok) return false;
    }
    if (saved || prescription.length > 0) {
      setSaved(null);
      setGuidanceText(DEFAULT_PHYSIO_NOTES);
      setGuidanceTyped(false);
    }
    onReplace(items);
    toast(`${name} added. Adjust the dose for this patient, then save.`);
    return true;
  };

  const closeSaveList = () => {
    setSaveListOpen(false);
    saveListButton.current?.focus();
  };

  /** Saving a list changes nothing about the prescription on screen. */
  const listSaved = (name: string) => {
    closeSaveList();
    toast(`List "${name}" saved.${isSaved ? "" : " This prescription is not saved yet."}`);
  };

  const validate = (): boolean => {
    if (!patientId) {
      toast.error("Choose a patient first.");
      return false;
    }
    if (prescription.length === 0) {
      toast.error("Add at least one exercise.");
      return false;
    }
    const gone = prescription.filter((i) => i.exercise.rxMode === "HIDDEN");
    if (gone.length) {
      toast.error(`Remove ${gone.map((i) => i.exercise.name).join(", ")}: no longer offered.`);
      return false;
    }
    const noSide = prescription.filter((i) => i.exercise.requiresSide && !i.side);
    if (noSide.length) {
      toast.error(`Choose the affected side for ${noSide.map((i) => i.exercise.name).join(", ")}.`);
      return false;
    }
    return true;
  };

  /** Create or update; returns the prescription id. */
  const persist = async (): Promise<string> => {
    const items = toPayload(prescription);
    let id: string;
    const notes = guidance.trim();
    if (editingRxId && !saveAsNew) {
      // "" clears the guidance; the PDF then leaves the box out.
      try {
        await updatePrescription(editingRxId, { items, physio_notes: notes });
      } catch (err) {
        if (err instanceof ApiError && err.status === 403 && !err.code) setRefusedRxId(editingRxId);
        throw err;
      }
      id = editingRxId;
    } else {
      const created = await createPrescription({
        patient_id: patientId,
        physio_notes: notes || undefined,
        status: "active",
        items,
      });
      id = created.id;
    }
    setSaved({ rxId: id, patientId, key });
    historyLoader.reload(patientId);
    loadSuggestions();
    return id;
  };

  const handleSave = async () => {
    if (!validate()) return;
    setBusy("save");
    try {
      const message = saveAsNew
        ? "Saved as a new prescription."
        : editingRxId
          ? "Prescription updated."
          : "Prescription saved.";
      await persist();
      toast(message);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not save the prescription.");
    } finally {
      setBusy(null);
    }
  };

  const handlePdf = async () => {
    if (!validate()) return;
    setBusy("pdf");
    try {
      const id = isSaved && editingRxId ? editingRxId : await persist();
      const { blob, filename } = await downloadPrescriptionPDF(id);
      saveBlob(blob, filename);
      toast(`Saved and downloaded ${filename}`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not create the PDF.");
    } finally {
      setBusy(null);
    }
  };

  /**
   * EL-3: save, download the PDF, then open WhatsApp with the message to the
   * patient's number. WhatsApp cannot take a file from a link, so the PDF is
   * attached by hand; the message carries no link (L-4).
   */
  const handleWhatsApp = async () => {
    if (clinicOnly || !validate()) return;
    // Opened now, inside the click, so the browser does not block it.
    const tab = window.open("", "_blank");
    setBusy("whatsapp");
    try {
      const id = isSaved && editingRxId ? editingRxId : await persist();
      const { blob, filename, whatsappLink } = await downloadPrescriptionPDF(id);
      saveBlob(blob, filename);
      if (whatsappLink && tab) {
        tab.opener = null;
        tab.location.href = whatsappLink;
        toast(`${filename} downloaded. Attach it in the WhatsApp chat.`);
      } else {
        tab?.close();
        toast.error("PDF downloaded, but WhatsApp could not be opened. Send the file from WhatsApp.");
      }
    } catch (err) {
      tab?.close();
      toast.error(err instanceof Error ? err.message : "Could not prepare the WhatsApp message.");
    } finally {
      setBusy(null);
    }
  };

  const status = !patientId
    ? null
    : editingRxId
      ? isSaved
        ? { tone: "ok", text: `Saved · ${editingRx ? rxDate(editingRx.created_at) : ""}` }
        : { tone: "warn", text: saveAsNew ? "Changed · not saved yet" : "Editing a saved prescription · unsaved changes" }
      : prescription.length
        ? { tone: "muted", text: "New prescription · not saved yet" }
        : null;

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="mb-4 flex shrink-0 flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 font-display text-xl font-bold text-ink">
          <ClipboardList className="h-5 w-5 text-grove" />
          Prescription
        </h2>
        {prescription.length > 0 && (
          <div className="ml-auto flex items-center gap-1">
            <button
              ref={saveListButton}
              type="button"
              onClick={() => setSaveListOpen(true)}
              aria-haspopup="dialog"
              className={headerButton}
            >
              <BookmarkPlus className="hidden h-3.5 w-3.5 sm:block" />
              Save as list
            </button>
            <button type="button" onClick={startNew} className={headerButton}>
              <FilePlus2 className="hidden h-3.5 w-3.5 sm:block" />
              Start new
            </button>
          </div>
        )}
      </div>

      {/* Patient */}
      <div className="mb-4 shrink-0 space-y-2">
        <span id="rx-patient-label" className="block text-[11px] font-bold uppercase tracking-wide text-muted-foreground">
          Patient
        </span>
        {showAddPatient ? (
          <AddPatientForm
            onCancel={() => setShowAddPatient(false)}
            onCreated={(p) => {
              selectPatient(p);
              setShowAddPatient(false);
              toast(`${patientName(p)} added.`);
            }}
            onUseExisting={(p) => {
              selectPatient(p);
              setShowAddPatient(false);
            }}
            canView={canViewPatients !== false}
            caseId={caseId}
          />
        ) : (
          <PatientPicker
            chosen={patient}
            onChange={selectPatient}
            onAddNew={() => setShowAddPatient(true)}
            canView={canViewPatients}
            canAdd={me === null || (!!me && can(me, "patients.create"))}
            caseId={caseId}
            locked={locked}
          />
        )}

        {patientId && !showAddPatient && history && history.length > 0 && (
          <div className="rounded-xl border border-line bg-card">
            <button
              type="button"
              onClick={() => setHistoryOpen((o) => !o)}
              aria-expanded={historyOpen}
              className="flex w-full cursor-pointer items-center gap-2 px-3 py-2.5 text-left text-sm font-semibold text-ink"
            >
              <History className="h-4 w-4 text-logo-teal-ink" />
              <span className="flex-1">Previous prescriptions ({history.length})</span>
              <span className="text-xs font-semibold text-grove">{historyOpen ? "Hide" : "Show"}</span>
            </button>
            {historyOpen && (
              <ul className="max-h-60 divide-y divide-line-soft overflow-y-auto border-t border-line">
                {history.map((rx) => {
                  const names = rx.items
                    .map((i) => (i.exercise?.title as string | undefined)?.toLowerCase())
                    .filter(Boolean);
                  const current = rx.id === editingRxId;
                  return (
                    <li key={rx.id} className="flex items-center gap-3 px-3 py-2.5">
                      <div className="min-w-0 flex-1">
                        <p className="text-sm font-semibold text-ink">
                          {rxDate(rx.created_at)}
                          <span className="ml-2 text-xs font-medium text-muted-foreground">
                            {rx.items.length} {rx.items.length === 1 ? "exercise" : "exercises"}
                            {changeRefusal(me, rx) === "colleague" && " · by a colleague"}
                          </span>
                        </p>
                        <p className="break-words text-xs capitalize text-muted-foreground">{names.join(", ")}</p>
                      </div>
                      {current ? (
                        <span className="rounded-md bg-grove-wash px-2 py-1 text-xs font-semibold text-grove">Open</span>
                      ) : (
                        <button
                          type="button"
                          onClick={() => openSaved(rx)}
                          className="h-8 cursor-pointer rounded-lg border border-line px-3 text-xs font-semibold text-ink hover:border-grove hover:text-grove"
                        >
                          Open
                        </button>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        )}
      </div>

      <div className="mb-4 flex shrink-0 gap-2">
        <ReadyListsPanel onUse={applyReadyList} />
        <SavedListsPanel onUse={applyReadyList} />
      </div>
      {saveListOpen && prescription.length > 0 && (
        <SaveListDialog items={prescription} onSaved={listSaved} onClose={closeSaveList} />
      )}

      {refusal && prescription.length > 0 && (
        <p role="status" className="mb-4 shrink-0 rounded-xl bg-info-wash px-3 py-2.5 text-sm font-medium text-ink">
          {refusalText(refusal, canCreateRx)}
        </p>
      )}

      {/* Exercises */}
      {prescription.length === 0 ? (
        <div className="flex flex-1 flex-col items-center justify-center rounded-2xl border-2 border-dashed border-line p-8 text-center">
          <span className="mb-3 grid h-11 w-11 place-items-center rounded-full bg-grove-wash text-grove">
            <ClipboardList className="h-5 w-5" />
          </span>
          <p className="font-semibold text-ink">No exercises yet</p>
          <p className="mt-1 max-w-[260px] text-sm text-muted-foreground">
            Add exercises from the library or use a list, then set the dose for each.
          </p>
        </div>
      ) : (
        <div className="-mr-2 min-h-0 flex-1 space-y-2.5 overflow-y-auto pb-4 pr-2">
          {[
            { title: "At home", items: home },
            { title: "In clinic", items: clinic },
          ].map(
            (part) =>
              part.items.length > 0 && (
                <section key={part.title} aria-label={part.title} className="space-y-2.5">
                  <h3 className="text-[11px] font-bold uppercase tracking-wide text-muted-foreground">{part.title}</h3>
                  <ol className="space-y-2.5">
                    {part.items.map((item, i) => (
                      <ExerciseRow
                        key={item.exercise.id}
                        index={i + 1}
                        item={item}
                        onChange={onChange}
                        onRemove={onRemove}
                        noteSuggestions={suggestions.notes}
                      />
                    ))}
                  </ol>
                </section>
              )
          )}

          <section className="space-y-2 rounded-2xl border border-line bg-card p-3.5 shadow-card">
            <label htmlFor="rx-guidance" className="block text-[11px] font-bold uppercase tracking-wide text-muted-foreground">
              Guidance for the patient
            </label>
            <textarea
              id="rx-guidance"
              rows={3}
              maxLength={GUIDANCE_MAX}
              value={guidance}
              onChange={(e) => typeGuidance(e.target.value)}
              placeholder="Shown on the PDF under the exercises (optional)"
              className="w-full resize-y rounded-[10px] border border-line bg-canvas/60 px-3 py-2 text-[13px] leading-relaxed text-ink placeholder:text-[#8a8fa6] transition-colors focus:border-grove focus:bg-card focus:outline-none focus:ring-2 focus:ring-grove/15"
            />
            <QuickPicks
              label="Quick guidance"
              options={suggestions.guidance}
              current={guidance}
              onPick={(phrase) => typeGuidance(addPhrase(guidance, /[.!?]$/.test(phrase) ? phrase : `${phrase}.`, " ", GUIDANCE_MAX))}
            />
          </section>
        </div>
      )}

      {/* Actions */}
      {/* Not sticky on a very low screen (open keyboard, 200% zoom): the form needs the room (EL-02). */}
      <div className="sticky bottom-0 [@media(max-height:500px)]:static -mx-4 shrink-0 border-t border-line bg-canvas/95 px-4 pb-3 pt-3 backdrop-blur sm:-mx-6 sm:px-6 lg:static lg:mx-0 lg:bg-transparent lg:px-0 lg:pb-0 lg:backdrop-blur-none">
        {status && (
          <p
            className={`mb-2 text-xs font-semibold ${
              status.tone === "ok" ? "text-ok" : status.tone === "warn" ? "text-warn" : "text-muted-foreground"
            }`}
          >
            {status.text}
          </p>
        )}
        <div className="flex gap-2">
          <button
            type="button"
            onClick={handleSave}
            disabled={busy !== null || prescription.length === 0 || (saveAsNew ? !canCreateRx : isSaved)}
            className="flex min-h-11 flex-1 cursor-pointer items-center justify-center gap-2 rounded-[10px] px-2 py-1 leading-tight border border-line bg-card text-sm font-semibold text-ink transition-colors hover:border-grove/40 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy === "save" ? <Loader2 className="h-4 w-4 shrink-0 animate-spin" /> : <Save className="h-4 w-4 shrink-0" />}
            {saveAsNew ? "Save as new" : isSaved ? "Saved" : editingRxId ? "Save changes" : "Save"}
          </button>
          <button
            type="button"
            onClick={handlePdf}
            disabled={busy !== null || prescription.length === 0 || (saveAsNew && !isSaved && !canCreateRx)}
            className="flex min-h-11 flex-[1.6] cursor-pointer items-center justify-center gap-2 rounded-[10px] px-2 py-1 leading-tight bg-grove text-sm font-semibold text-white shadow-primary transition-colors hover:bg-grove-hover disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy === "pdf" ? <Loader2 className="h-4 w-4 shrink-0 animate-spin" /> : <Download className="h-4 w-4 shrink-0" />}
            {busy === "pdf" ? "Preparing PDF..." : isSaved ? "Download PDF" : "Save & download PDF"}
          </button>
        </div>
        <button
          type="button"
          onClick={handleWhatsApp}
          disabled={busy !== null || prescription.length === 0 || clinicOnly || (saveAsNew && !isSaved && !canCreateRx)}
          aria-describedby={clinicOnly ? "rx-whatsapp-why" : undefined}
          className="mt-2 flex h-10 w-full cursor-pointer items-center justify-center gap-2 rounded-[10px] border border-grove/40 bg-card text-sm font-semibold text-grove transition-colors hover:bg-grove-wash disabled:cursor-not-allowed disabled:opacity-50"
        >
          {busy === "whatsapp" ? <Loader2 className="h-4 w-4 animate-spin" /> : <MessageCircle className="h-4 w-4" />}
          {busy === "whatsapp" ? "Preparing..." : "Send on WhatsApp"}
        </button>
        {clinicOnly && (
          <p id="rx-whatsapp-why" className="mt-1.5 text-center text-xs font-medium text-muted-foreground">
            Nothing to do at home, so there is no home programme to send.
          </p>
        )}
      </div>
    </div>
  );
}
