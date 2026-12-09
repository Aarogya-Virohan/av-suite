"use client"

/*
 * One photograph slot on the intake screen. The photo is taken with the live
 * camera and nothing else: there is no gallery or file upload anywhere (a
 * file input would give an iPhone its photo library even with a capture
 * attribute). After a photo there is a preview and "Retake". Where there is no
 * camera to use (a desktop, or the camera was not allowed) the slot shows one
 * calm message. Same props as before, so the page logic around it is unchanged.
 */

import { useState, useSyncExternalStore } from "react"

import { CAMERA_MESSAGE, detectCameraAvailable } from "@/lib/camera-support"
import type { CaptureLevel } from "@/lib/tilt"

import CameraCapture, { requestMotionPermission } from "./CameraCapture"
import type { CaptureView } from "./CameraCapture"

interface UploadZoneProps {
  label: string
  view: CaptureView
  setImage: (image: string) => void
  setImageFile: (file: File) => void
  setSource: (source: "camera") => void
  // Phone tilt at capture; null for a device without a sensor.
  setLevel: (level: CaptureLevel | null) => void
  required?: boolean
  // "Front photo is required", shown after a Continue with this slot empty.
  error?: string | null
}

function ViewFigure({ view }: { view: CaptureView }) {
  // A plain figure so an empty slot shows which way the patient faces.
  return (
    <svg viewBox="0 0 60 120" className="h-20 w-10 text-[#C9C0AA]" aria-hidden>
      <circle cx="30" cy="14" r="9" fill="currentColor" />
      {view === "side" ? (
        <>
          <rect x="24" y="26" width="13" height="40" rx="6" fill="currentColor" />
          <rect x="25" y="64" width="10" height="46" rx="5" fill="currentColor" />
          <path d="M38 12 l5 3 l-5 2 z" fill="currentColor" />
        </>
      ) : (
        <>
          <rect x="17" y="26" width="26" height="40" rx="8" fill="currentColor" />
          <rect x="18" y="64" width="10" height="46" rx="5" fill="currentColor" />
          <rect x="32" y="64" width="10" height="46" rx="5" fill="currentColor" />
          <rect x="9" y="28" width="7" height="34" rx="3.5" fill="currentColor" />
          <rect x="44" y="28" width="7" height="34" rx="3.5" fill="currentColor" />
          {view === "front" && <circle cx="30" cy="16" r="2" fill="#F3EEE2" />}
        </>
      )}
    </svg>
  )
}

export default function UploadZone({
  label,
  view,
  setImage,
  setImageFile,
  setSource,
  setLevel,
  required = false,
  error = null,
}: UploadZoneProps) {
  const [cameraOpen, setCameraOpen] = useState(false)
  const [thumb, setThumb] = useState<string | null>(null)
  // The camera was not allowed or could not start on this device.
  const [cameraRefused, setCameraRefused] = useState(false)
  // Server render and first paint assume a phone; the browser then corrects it.
  const cameraAvailable = useSyncExternalStore(
    () => () => {},
    detectCameraAvailable,
    () => true,
  )
  const noCamera = !cameraAvailable || cameraRefused

  return (
    <div className={`flex flex-row overflow-hidden rounded-2xl border bg-[#FFFDF7] sm:flex-col ${error ? "border-[#B4231B]" : "border-[#E3DCCB]"}`}>
      <div className="relative flex w-28 flex-none items-center justify-center bg-[#F3EEE2] sm:aspect-[3/4] sm:w-auto">
        {thumb ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={thumb} alt={`${label} photograph`} className="absolute inset-0 h-full w-full object-cover" />
        ) : (
          <ViewFigure view={view} />
        )}
        {thumb && (
          <span className="absolute left-1.5 top-1.5 rounded-full bg-[#1C7A54]/90 px-2 py-0.5 text-[10px] font-medium text-white backdrop-blur-md sm:left-2 sm:top-2 sm:px-2.5 sm:py-1 sm:text-[11px]">
            Captured
          </span>
        )}
      </div>

      <div className="flex min-w-0 flex-1 flex-col gap-2 p-3">
        <p className="text-[15px] font-semibold text-[#141A33]">
          {label}
          {required && (
            <span className="ml-0.5 text-[#B4231B]" aria-hidden="true">
              *
            </span>
          )}
        </p>
        {noCamera && !thumb ? (
          <p role="status" className="rounded-xl bg-[#F3EEE2] px-3 py-2.5 text-[13px] leading-relaxed text-[#5D6380]">
            {CAMERA_MESSAGE}
          </p>
        ) : (
          <button
            type="button"
            onClick={() => {
              // Must start inside this tap for iOS to grant motion access.
              void requestMotionPermission()
              setCameraRefused(false)
              setCameraOpen(true)
            }}
            className="h-10 rounded-xl bg-[#4E888F] text-[13px] font-semibold text-white transition hover:bg-[#3B6A70]"
          >
            {thumb ? "Retake" : "Use camera"}
          </button>
        )}
        {error && (
          <p role="alert" className="text-[12px] font-medium text-[#B4231B]">
            {error}
          </p>
        )}
      </div>

      {cameraOpen && (
        <CameraCapture
          view={view}
          label={label}
          onCapture={(file, previewUrl, level) => {
            setThumb(previewUrl)
            setImage(previewUrl)
            setImageFile(file)
            setSource("camera")
            setLevel(level)
          }}
          onClose={() => setCameraOpen(false)}
          onUnavailable={() => setCameraRefused(true)}
        />
      )}
    </div>
  )
}
