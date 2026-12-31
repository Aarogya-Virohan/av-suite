"use client";

import React, { useEffect, useRef, useState } from "react";
import { Bookmark, Loader2, Search, Trash2 } from "lucide-react";
import type { PrescriptionItem } from "@/types/exercise";
import { ApiError, deleteTemplate, fetchTemplates, type ExerciseTemplate } from "@/lib/api";
import { toast } from "@/components/ui/toaster";
import { displayTitle } from "@/lib/displayTitle";
import { ListDialog } from "./ListDialog";
import { exercisesText, listError, listItems, searchLists } from "./saved-lists";

interface SavedListsPanelProps {
  /** Fill a new prescription. False: the user chose to keep what is on screen. */
  onUse: (items: PrescriptionItem[], name: string) => boolean;
}

/** Longer lists and descriptions start short, with "Show all". */
const NAMES_SHOWN = 4;
const DESCRIPTION_SHOWN = 120;

/** Description and exercise names, all of them readable before "Use" (EL-04). */
export function ListContent({
  name,
  description,
  exercises,
}: {
  name: string;
  description: string | null;
  exercises: string[];
}) {
  const [all, setAll] = useState(false);
  const longDescription = (description?.length ?? 0) > DESCRIPTION_SHOWN;
  const long = longDescription || exercises.length > NAMES_SHOWN;
  const shown = all ? exercises : exercises.slice(0, NAMES_SHOWN);
  const hidden = exercises.length - shown.length;
  return (
    <>
      {description && (
        <p className={`break-words text-xs text-ink-2 ${longDescription && !all ? "line-clamp-3" : ""}`}>{description}</p>
      )}
      <p className="break-words text-xs text-muted-foreground">
        {shown.join(", ")}
        {hidden > 0 && ` and ${hidden} more`}
      </p>
      {long && (
        <button
          type="button"
          onClick={() => setAll((v) => !v)}
          aria-expanded={all}
          aria-label={`${all ? "Show less" : "Show all"} of ${name}`}
          className="-mb-2 min-h-10 cursor-pointer pr-3 text-xs font-semibold text-grove"
        >
          {all ? "Show less" : "Show all"}
        </button>
      )}
    </>
  );
}

/** With more lists than this, there is a search field. */
const SEARCH_ABOVE = 8;

/** What is inside the dialog: loading, error, or the lists. */
export function SavedListsView({
  lists,
  loadError,
  actionError,
  search,
  busyId,
  onSearch,
  onRetry,
  onUse,
  onDelete,
}: {
  lists: ExerciseTemplate[] | null;
  loadError: string | null;
  /** A "Use" or delete that did not work. */
  actionError: string | null;
  search: string;
  /** The list being deleted. */
  busyId: string | null;
  onSearch: (search: string) => void;
  onRetry: () => void;
  onUse: (list: ExerciseTemplate) => void;
  onDelete: (list: ExerciseTemplate) => void;
}) {
  if (loadError) {
    return (
      <div className="p-4 text-center">
        <p role="alert" className="text-sm text-ink-2">
          {loadError}
        </p>
        <button
          type="button"
          onClick={onRetry}
          className="mt-3 h-10 cursor-pointer rounded-[10px] border border-line bg-card px-4 text-sm font-semibold text-ink hover:border-grove/40"
        >
          Try again
        </button>
      </div>
    );
  }
  if (lists === null) {
    return (
      <p className="flex items-center justify-center gap-2 p-4 text-sm text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin text-grove" />
        Loading...
      </p>
    );
  }
  if (lists.length === 0) {
    return (
      <p className="p-4 text-center text-sm text-muted-foreground">
        No saved lists yet. Add exercises, set the dose, then choose Save as list.
      </p>
    );
  }

  const searchable = lists.length > SEARCH_ABOVE;
  const shown = searchable ? searchLists(lists, search) : lists;

  return (
    <div className="space-y-3">
      {searchable && (
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-muted-foreground" />
          <input
            type="text"
            value={search}
            onChange={(e) => onSearch(e.target.value)}
            aria-label="Search saved lists"
            placeholder="Search by name"
            className="h-10 w-full rounded-[10px] border border-line bg-card pl-9 pr-3 text-sm text-ink placeholder:text-[#8a8fa6] focus:border-grove focus:outline-none focus:ring-2 focus:ring-grove/15"
          />
        </div>
      )}
      {actionError && (
        <p role="alert" className="rounded-xl bg-danger-wash p-3 text-sm text-danger">
          {actionError}
        </p>
      )}
      {shown.length === 0 ? (
        <p className="p-4 text-center text-sm text-muted-foreground">No list matches your search.</p>
      ) : (
        <ul className="divide-y divide-line-soft overflow-hidden rounded-xl border border-line bg-card">
          {shown.map((list) => (
            <li key={list.id} className="flex items-center gap-2 px-3 py-2.5">
              <div className="min-w-0 flex-1">
                <p className="break-words text-sm font-semibold text-ink">{list.name}</p>
                <p className="flex items-center gap-2 whitespace-nowrap text-xs font-medium text-muted-foreground">
                  {exercisesText(list.items.length)}
                  {list.is_global && (
                    <span className="rounded bg-grove-wash px-1.5 py-0.5 text-[10px] font-bold uppercase text-grove">AV</span>
                  )}
                </p>
                <ListContent
                  name={list.name}
                  description={list.description}
                  exercises={listItems(list).items.map((i) => displayTitle(i.exercise.name))}
                />
              </div>
              <button
                type="button"
                onClick={() => onUse(list)}
                disabled={busyId === list.id}
                className="h-10 shrink-0 cursor-pointer whitespace-nowrap rounded-[10px] border border-line px-4 text-sm font-semibold text-ink hover:border-grove hover:text-grove disabled:opacity-50"
              >
                Use
              </button>
              {!list.is_global && (
                <button
                  type="button"
                  onClick={() => onDelete(list)}
                  disabled={busyId !== null}
                  aria-label={`Delete list ${list.name}`}
                  className="grid h-10 w-10 shrink-0 cursor-pointer place-items-center rounded-[10px] text-muted-foreground hover:bg-danger-wash hover:text-danger disabled:opacity-50"
                >
                  {busyId === list.id ? <Loader2 className="h-4 w-4 animate-spin" /> : <Trash2 className="h-4 w-4" />}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Mounted each time it is opened, so the lists are always loaded afresh. */
function SavedListsDialog({ onUse, onClose }: { onUse: SavedListsPanelProps["onUse"]; onClose: () => void }) {
  const [lists, setLists] = useState<ExerciseTemplate[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    fetchTemplates()
      .then((rows) => active && setLists(rows))
      .catch((err) => active && setLoadError(listError(err, "Could not load the saved lists.")));
    return () => {
      active = false;
    };
  }, [attempt]);

  const use = (list: ExerciseTemplate) => {
    const { items, leftOut } = listItems(list);
    if (items.length === 0) {
      setActionError("None of the exercises in this list are in the library any more.");
      return;
    }
    if (!onUse(items, list.name)) return;
    onClose();
    if (leftOut) {
      toast.error(`${exercisesText(leftOut)} of this list ${leftOut === 1 ? "is" : "are"} no longer in the library.`);
    }
  };

  const remove = async (list: ExerciseTemplate) => {
    const ok = window.confirm(
      `Delete the list "${list.name}"? It will be gone for everyone in your clinic. Saved prescriptions are not affected.`
    );
    if (!ok) return;
    setActionError(null);
    setBusyId(list.id);
    try {
      await deleteTemplate(list.id);
    } catch (err) {
      // 404: someone else already deleted it, which is what was asked for.
      if (!(err instanceof ApiError && err.status === 404)) {
        setActionError(listError(err, "Could not delete the list."));
        setBusyId(null);
        return;
      }
    }
    setLists((prev) => prev?.filter((l) => l.id !== list.id) ?? null);
    setBusyId(null);
  };

  return (
    <ListDialog
      title="Saved lists"
      className="h-[92vh] max-w-2xl sm:h-[80vh]"
      onClose={onClose}
      onOutside={onClose}
    >
      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain p-3 sm:p-4">
        <SavedListsView
          lists={lists}
          loadError={loadError}
          actionError={actionError}
          search={search}
          busyId={busyId}
          onSearch={setSearch}
          onRetry={() => {
            setLoadError(null);
            setAttempt((n) => n + 1);
          }}
          onUse={use}
          onDelete={remove}
        />
      </div>
    </ListDialog>
  );
}

/** The "Saved lists" button and its dialog. Nothing is loaded until it opens. */
export function SavedListsPanel({ onUse }: SavedListsPanelProps) {
  const [open, setOpen] = useState(false);
  const buttonRef = useRef<HTMLButtonElement>(null);

  return (
    <div className="min-w-0 flex-1">
      <button
        ref={buttonRef}
        type="button"
        onClick={() => setOpen(true)}
        aria-haspopup="dialog"
        className="flex min-h-11 w-full cursor-pointer items-center gap-2 rounded-xl border border-line bg-card px-3 py-2.5 text-left text-sm font-semibold text-ink hover:border-grove/40"
      >
        <Bookmark className="h-4 w-4 shrink-0 text-logo-teal-ink" />
        <span className="flex-1 whitespace-nowrap">Saved lists</span>
        <span className="hidden text-xs font-semibold text-grove sm:inline">Open</span>
      </button>
      {open && (
        <SavedListsDialog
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
