import type { PhotoAngle } from "@/types/exercise";

/** Live camera, back camera first (the phone's rear lens). */
export function cameraConstraints(): MediaStreamConstraints {
  return {
    video: { facingMode: { ideal: "environment" }, width: { ideal: 1600 }, height: { ideal: 1600 } },
    audio: false,
  };
}

export function cameraAvailable(): boolean {
  return typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia;
}

/** A calm sentence for each way the camera can be unavailable. */
export function cameraErrorMessage(err: { name?: string } | null | undefined): string {
  const tail = " You can use Upload photo instead.";
  switch (err?.name) {
    case "NotAllowedError":
    case "SecurityError":
      return "Please allow camera access in your browser to take a photo." + tail;
    case "NotFoundError":
    case "OverconstrainedError":
      return "No camera was found on this device." + tail;
    case "NotReadableError":
      return "The camera is being used by another app." + tail;
    default:
      return "The camera could not be opened." + tail;
  }
}

export function photoFileName(angle: PhotoAngle): string {
  return `${angle}-photo.jpg`;
}
