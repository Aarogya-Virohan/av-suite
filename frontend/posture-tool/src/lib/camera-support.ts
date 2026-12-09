/**
 * Photos in the posture tool come from the live camera only, and the tool is
 * used on a phone. When there is no camera to use (a desktop computer, or the
 * camera was not allowed) the person sees this one calm message.
 */
export const CAMERA_MESSAGE = "Please open this on your phone and allow the camera to take photos."

/**
 * A phone or tablet has a touch screen and a camera API. A desktop computer
 * (no touch) gets the message instead of the camera button.
 */
export function cameraAvailable(env: { hasCameraApi: boolean; touchPoints: number; coarsePointer: boolean }): boolean {
  return env.hasCameraApi && (env.touchPoints > 0 || env.coarsePointer)
}

/** Reads the browser. Server render and first paint assume a phone, so the camera button is the default. */
export function detectCameraAvailable(): boolean {
  if (typeof window === "undefined" || typeof navigator === "undefined") return true
  return cameraAvailable({
    hasCameraApi: typeof navigator.mediaDevices?.getUserMedia === "function",
    touchPoints: navigator.maxTouchPoints ?? 0,
    coarsePointer: typeof window.matchMedia === "function" && window.matchMedia("(pointer: coarse)").matches,
  })
}
