// Stops the browser's own image menu ("Copy image", "Save image") from opening
// on a long press or a double tap while the clinician zooms or moves points on
// a photograph. Pinch zoom and dragging use pointer events and are not touched:
// only the context menu event is cancelled.
export function blockImageMenu(e: { preventDefault: () => void }) {
  e.preventDefault()
}
