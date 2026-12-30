"use client";

import React, { useRef, useState } from "react";
import { Loader2 } from "lucide-react";
import type { PrescriptionItem } from "@/types/exercise";
import type { ExerciseTemplate } from "@/lib/api";
import { ListDialog } from "./ListDialog";
import {
  DESCRIPTION_MAX,
  EXERCISES_MAX,
  NAME_MAX,
  exercisesText,
  listError,
  listPayload,
  replaceList,
  saveList,
} from "./saved-lists";

const field =
  "w-full rounded-[10px] border border-line bg-card px-3 text-sm text-ink focus:border-grove focus:outline-none focus:ring-2 focus:ring-grove/15";
const secondary =
  "h-10 cursor-pointer rounded-[10px] border border-line bg-card px-4 text-sm font-semibold text-ink hover:border-grove/40 disabled:cursor-not-allowed disabled:opacity-50";
const primary =
  "flex h-10 cursor-pointer items-center justify-center gap-2 rounded-[10px] bg-grove px-4 text-sm font-semibold text-white shadow-primary hover:bg-grove-hover disabled:cursor-not-allowed disabled:opacity-50";

export function SaveListForm({
  name,
  description,
  items,
  exists,
  busy,
  error,
  onName,
  onDescription,
  onSave,
  onReplace,
  onRename,
  onCancel,
}: {
  name: string;
  description: string;
  items: PrescriptionItem[];
  /** The clinic already has a list with the typed name: ask before replacing. */
  exists: boolean;
  busy: boolean;
  error: string | null;
  onName: (name: string) => void;
  onDescription: (description: string) => void;
  onSave: () => void;
  onReplace: () => void;
  onRename: () => void;
  onCancel: () => void;
}) {
  const tooMany = items.length > EXERCISES_MAX;
  const hasNotes = items.some((i) => i.note?.trim());

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        // Enter never replaces: only the Replace button does.
        if (!exists && !tooMany) onSave();
      }}
      className="min-h-0 space-y-3 overflow-y-auto p-4"
    >
      <label className="block">
        <span className="mb-1 block text-xs font-semibold text-ink-2">Name</span>
        {/* Read only, not disabled, while saving: the focus stays in the dialog. */}
        <input
          autoFocus
          required
          value={name}
          readOnly={busy}
          maxLength={NAME_MAX}
          onChange={(e) => onName(e.target.value)}
          className={`h-10 ${field}`}
        />
      </label>
      <label className="block">
        <span className="mb-1 block text-xs font-semibold text-ink-2">When to use it (optional)</span>
        <textarea
          rows={2}
          value={description}
          readOnly={busy}
          maxLength={DESCRIPTION_MAX}
          onChange={(e) => onDescription(e.target.value)}
          className={`resize-y py-2 ${field}`}
        />
      </label>
      <div className="space-y-1.5 text-xs leading-relaxed text-muted-foreground">
        <p>
          Saves the {exercisesText(items.length)} on screen with their dose and notes. Everyone in your clinic can use,
          replace or delete this list.
        </p>
        <p>The side and the guidance text are not part of the list.</p>
        {hasNotes && <p>The notes are saved too. Please remove anything that is about one patient only.</p>}
      </div>
      {tooMany && (
        <p role="alert" className="text-sm text-danger">
          A list can have up to {EXERCISES_MAX} exercises.
        </p>
      )}
      {error && (
        <p role="alert" className="rounded-xl bg-danger-wash p-3 text-sm text-danger">
          {error}
        </p>
      )}
      {exists ? (
        <div className="space-y-2">
          <p role="alert" className="text-sm font-semibold text-ink">
            A list with this name already exists. Replace it for everyone in your clinic?
          </p>
          {/* "Choose another name" sits where "Save list" was, so a double
              click on "Save list" cannot replace anything. */}
          <div className="flex flex-wrap justify-end gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={(e) => {
                if (e.detail <= 1) onReplace();
              }}
              className={secondary}
            >
              {busy ? "Saving..." : "Replace"}
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={(e) => {
                e.currentTarget.form?.querySelector("input")?.focus();
                onRename();
              }}
              className={primary}
            >
              Choose another name
            </button>
          </div>
        </div>
      ) : (
        <div className="flex justify-end gap-2">
          <button type="button" disabled={busy} onClick={onCancel} className={secondary}>
            Cancel
          </button>
          <button type="submit" disabled={busy || tooMany || !name.trim()} className={primary}>
            {busy && <Loader2 className="h-4 w-4 animate-spin" />}
            Save list
          </button>
        </div>
      )}
    </form>
  );
}

export function SaveListDialog({
  items,
  onSaved,
  onClose,
}: {
  items: PrescriptionItem[];
  onSaved: (name: string) => void;
  onClose: () => void;
}) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [existing, setExisting] = useState<ExerciseTemplate | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // A ref, so that a second Enter or click is stopped before the next render.
  const saving = useRef(false);

  const close = () => {
    if (!saving.current) onClose();
  };

  const run = async (step: () => Promise<void>) => {
    if (saving.current || !name.trim()) return;
    saving.current = true;
    setBusy(true);
    setError(null);
    try {
      await step();
    } catch (err) {
      setError(listError(err, "Could not save the list. Please try again."));
    } finally {
      saving.current = false;
      setBusy(false);
    }
  };

  const save = () =>
    run(async () => {
      const result = await saveList(listPayload(name, description, items));
      if ("exists" in result) setExisting(result.exists);
      else onSaved(result.saved);
    });

  const replace = () =>
    run(async () => {
      if (existing) onSaved(await replaceList(existing, listPayload(name, description, items)));
    });

  return (
    <ListDialog
      title="Save as list"
      className="max-h-[92vh] max-w-md"
      onClose={close}
      onOutside={() => {
        if (!name && !description) close();
      }}
    >
      <SaveListForm
        name={name}
        description={description}
        items={items}
        exists={existing !== null}
        busy={busy}
        error={error}
        onName={(value) => {
          setName(value);
          // The question was about the old name; the check runs again.
          setExisting(null);
        }}
        onDescription={setDescription}
        onSave={save}
        onReplace={replace}
        onRename={() => setExisting(null)}
        onCancel={close}
      />
    </ListDialog>
  );
}
