import React, { useState } from "react";
import { Exercise, PatientGender } from "@/types/exercise";
import { Camera, Check, Tags, ImageOff, Lock, Maximize2, Play, Plus, ShieldAlert, Users } from "lucide-react";
import { ImageViewer } from "@/components/library/ImageViewer";
import { ExpandableText } from "@/components/library/ExpandableText";
import { cn } from "@/lib/utils";
import { displayTitle } from "@/lib/displayTitle";
import { pictureCandidates } from "@/lib/exerciseImage";

interface ExerciseCardProps {
  exercise: Exercise;
  isAdded: boolean;
  onAdd: (exercise: Exercise) => void;
  /** Shown only to users who may add clinic photos (exercises.edit). */
  onEditPhotos?: (exercise: Exercise) => void;
  /** Own exercises only; global ones are read-only for clinics (EL-D-008). */
  onEditCategories?: (exercise: Exercise) => void;
  /** Gender of the patient chosen on the prescription (EL-7). */
  patientGender?: PatientGender | null;
}

export function ExerciseCard({
  exercise,
  isAdded,
  onAdd,
  onEditPhotos,
  onEditCategories,
  patientGender,
}: ExerciseCardProps) {
  const [failed, setFailed] = useState<string[]>([]);
  const [viewing, setViewing] = useState(false);
  // The library picture always stays. The clinic's own photos are extra: they
  // open from the photo button and print under the exercise in the prescription.
  const libraryUrl = pictureCandidates(exercise, patientGender).find((url) => !failed.includes(url));
  const showImage = !!libraryUrl;
  const photoCount = exercise.photos?.length ?? 0;
  const viewerSrc = showImage ? libraryUrl : null;

  const zoomButton = (src: string, onError?: () => void) => (
    <button
      type="button"
      onClick={() => setViewing(true)}
      aria-label={`View the ${exercise.name} picture full size`}
      className="group/img relative h-full w-full cursor-zoom-in focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-grove/25"
    >
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        key={src}
        src={src}
        alt=""
        loading="lazy"
        decoding="async"
        referrerPolicy="no-referrer"
        onError={onError}
        className="h-full w-full object-contain"
      />
      <span className="absolute bottom-1 right-1 grid h-6 w-6 place-items-center rounded-md bg-midnight/60 text-white opacity-80 group-hover/img:opacity-100">
        <Maximize2 className="h-3.5 w-3.5" aria-hidden />
      </span>
    </button>
  );

  return (
    <article className="group grid grid-cols-[auto_minmax(0,1fr)] items-start gap-x-3.5 gap-y-1 rounded-2xl border border-line bg-card p-3 shadow-card transition-colors hover:border-grove/30">
      <div className="grid h-[92px] sm:row-span-2 w-[132px] shrink-0 place-items-center overflow-hidden rounded-xl border border-line-soft bg-white sm:h-[104px] sm:w-[148px]">
        {showImage && libraryUrl ? (
          zoomButton(libraryUrl, () => setFailed((seen) => [...seen, libraryUrl]))
        ) : exercise.videoUrl ? (
          <a
            href={exercise.videoUrl}
            target="_blank"
            rel="noopener noreferrer"
            aria-label={`Watch the ${exercise.name} demo video (opens in a new tab)`}
            className="flex h-full w-full flex-col items-center justify-center gap-1 text-grove transition-colors hover:bg-grove-wash focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-grove/25"
          >
            <Play className="h-5 w-5" aria-hidden />
            <span className="text-[11px] font-semibold">Watch video</span>
          </a>
        ) : (
          <ImageOff className="h-5 w-5 text-[#b9b3a4]" aria-hidden />
        )}
      </div>

      <div className="min-w-0">
        {/* The buttons drop under the title when the column is too narrow
            for both (phones), so a long title is never hidden behind them. */}
        <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-2">
          <div className="min-w-0 flex-1 basis-32">
            <h3 className="font-display text-[15px] font-bold leading-snug text-ink">
              {displayTitle(exercise.name)}
            </h3>
            <div className="mt-1 flex flex-wrap items-center gap-1.5">
              <span className="rounded-md bg-grove-wash px-1.5 py-0.5 text-[11px] font-bold uppercase tracking-wide text-grove">
                {exercise.bodyPart}
              </span>
              {photoCount > 0 && (
                <span className="rounded-md bg-info-wash px-1.5 py-0.5 text-[11px] font-bold uppercase tracking-wide text-info">
                  Clinic photo{photoCount > 1 ? "s" : ""}
                </span>
              )}
              {exercise.rxMode === "BLOCKED" && (
                <span
                  title="Done by the therapist in the clinic. It cannot go on a home prescription."
                  className="inline-flex items-center gap-1 rounded-md bg-danger-wash px-1.5 py-0.5 text-[11px] font-bold uppercase tracking-wide text-danger"
                >
                  <ShieldAlert className="h-2.5 w-2.5" />
                  Therapist only
                </span>
              )}
              {exercise.rxMode === "CAREGIVER" && (
                <span className="inline-flex items-center gap-1 rounded-md bg-info-wash px-1.5 py-0.5 text-[11px] font-bold uppercase tracking-wide text-info">
                  <Users className="h-2.5 w-2.5" />
                  Caregiver-assisted
                </span>
              )}
              {!exercise.isFree && (
                <span className="inline-flex items-center gap-1 rounded-md bg-warn-wash px-1.5 py-0.5 text-[11px] font-bold uppercase tracking-wide text-warn">
                  <Lock className="h-2.5 w-2.5" />
                  Paid
                </span>
              )}
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-1.5">
          {onEditCategories && !exercise.isGlobal && (
            <button
              type="button"
              onClick={() => onEditCategories(exercise)}
              aria-label={`Categories for ${exercise.name}`}
              title="Categories"
              className="grid h-10 w-10 sm:h-9 sm:w-9 cursor-pointer place-items-center rounded-[10px] border border-line text-grove transition-colors hover:bg-grove-wash focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-grove/25"
            >
              <Tags className="h-4 w-4" />
            </button>
          )}
          {onEditPhotos && (
            <button
              type="button"
              onClick={() => onEditPhotos(exercise)}
              aria-label={`Clinic photos for ${exercise.name}`}
              title="Clinic photos"
              className="grid h-10 w-10 sm:h-9 sm:w-9 cursor-pointer place-items-center rounded-[10px] border border-line text-grove transition-colors hover:bg-grove-wash focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-grove/25"
            >
              <Camera className="h-4 w-4" />
            </button>
          )}
          {exercise.rxMode === "BLOCKED" ? (
            <span
              title="Therapist-applied or supervised in clinic. Not for home programmes."
              className="flex h-10 sm:h-9 shrink-0 cursor-not-allowed items-center rounded-[10px] border border-line px-3 text-[12px] font-semibold text-muted-foreground"
            >
              Not for home
            </span>
          ) : (
          <button
            type="button"
            disabled={isAdded}
            onClick={() => onAdd(exercise)}
            aria-label={isAdded ? `${exercise.name} added` : `Add ${exercise.name}`}
            className={cn(
              "flex h-10 sm:h-9 shrink-0 cursor-pointer items-center gap-1.5 rounded-[10px] px-3 text-[13px] font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-grove/25",
              isAdded
                ? "cursor-default bg-ok-wash text-ok"
                : "bg-grove text-white shadow-primary hover:bg-grove-hover"
            )}
          >
            {isAdded ? <Check className="h-4 w-4" /> : <Plus className="h-4 w-4" />}
            {isAdded ? "Added" : "Add"}
          </button>
          )}
          </div>
        </div>
      </div>
      {/* Full width under the picture on phones; beside it from sm up. */}
      <ExpandableText text={exercise.instructions} className="col-span-2 sm:col-span-1 sm:col-start-2" />
      {viewing && viewerSrc && (
        <ImageViewer src={viewerSrc} title={exercise.name} onClose={() => setViewing(false)} />
      )}
    </article>
  );
}
