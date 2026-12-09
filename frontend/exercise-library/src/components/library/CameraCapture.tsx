"use client";

import React, { useEffect, useRef, useState } from "react";
import { Camera, X } from "lucide-react";
import { cameraAvailable, cameraConstraints, cameraErrorMessage } from "@/lib/camera";

interface CameraCaptureProps {
  label: string;
  fileName: string;
  onCapture: (file: File) => void;
  onClose: () => void;
}

/**
 * Live camera for a clinic photo (getUserMedia). On a phone the back camera
 * opens first. The picture is taken from the live view and handed back as a
 * JPEG file, the same as an uploaded one.
 */
export function CameraCapture({ label, fileName, onCapture, onClose }: CameraCaptureProps) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const [ready, setReady] = useState(false);
  const [problem, setProblem] = useState<string | null>(() =>
    cameraAvailable() ? null : cameraErrorMessage({ name: "NotFoundError" })
  );
  // Latest onClose without restarting the camera on every parent render.
  const onCloseRef = useRef(onClose);
  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    let cancelled = false;
    if (!cameraAvailable()) return;
    navigator.mediaDevices
      .getUserMedia(cameraConstraints())
      .then((stream) => {
        if (cancelled) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }
        streamRef.current = stream;
        const video = videoRef.current;
        if (video) {
          video.srcObject = stream;
          void video.play().catch(() => undefined);
        }
      })
      .catch((err: { name?: string }) => {
        if (!cancelled) setProblem(cameraErrorMessage(err));
      });
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onCloseRef.current();
    window.addEventListener("keydown", onKey);
    return () => {
      cancelled = true;
      window.removeEventListener("keydown", onKey);
      streamRef.current?.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    };
  }, []);

  const capture = () => {
    const video = videoRef.current;
    if (!video || !video.videoWidth) return;
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d")?.drawImage(video, 0, 0, canvas.width, canvas.height);
    canvas.toBlob(
      (blob) => {
        if (!blob) {
          setProblem("The photo could not be taken. Please try again, or use Upload photo.");
          return;
        }
        onCapture(new File([blob], fileName, { type: "image/jpeg" }));
      },
      "image/jpeg",
      0.9
    );
  };

  return (
    <div className="fixed inset-0 z-[60] flex flex-col bg-black" role="dialog" aria-modal="true" aria-label={`Take ${label.toLowerCase()} photo`}>
      <div className="flex items-center justify-between px-4 py-3 text-white">
        <p className="text-sm font-semibold">{label} photo</p>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close camera"
          className="grid h-9 w-9 cursor-pointer place-items-center rounded-[10px] hover:bg-white/15 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/50"
        >
          <X className="h-5 w-5" />
        </button>
      </div>
      <div className="relative flex min-h-0 flex-1 items-center justify-center">
        {problem ? (
          <p className="max-w-sm px-6 text-center text-sm text-white">{problem}</p>
        ) : (
          <video
            ref={videoRef}
            playsInline
            muted
            autoPlay
            onLoadedMetadata={() => setReady(true)}
            className="h-full w-full object-contain"
          />
        )}
      </div>
      <div className="flex justify-center px-4 py-5">
        {problem ? (
          <button
            type="button"
            onClick={onClose}
            className="h-11 cursor-pointer rounded-[10px] bg-white px-5 text-sm font-semibold text-ink"
          >
            Back
          </button>
        ) : (
          <button
            type="button"
            onClick={capture}
            disabled={!ready}
            className="flex h-12 cursor-pointer items-center gap-2 rounded-full bg-white px-6 text-sm font-semibold text-ink disabled:cursor-default disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/60"
          >
            <Camera className="h-5 w-5" aria-hidden />
            Capture
          </button>
        )}
      </div>
    </div>
  );
}
