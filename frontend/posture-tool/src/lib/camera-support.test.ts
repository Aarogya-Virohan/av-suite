import { describe, expect, it } from "vitest"

import { CAMERA_MESSAGE, cameraAvailable } from "./camera-support"

describe("cameraAvailable (Issue 4)", () => {
  it("a phone with a camera API is fine", () => {
    expect(cameraAvailable({ hasCameraApi: true, touchPoints: 5, coarsePointer: true })).toBe(true)
  })

  it("a tablet that reports only a coarse pointer is fine", () => {
    expect(cameraAvailable({ hasCameraApi: true, touchPoints: 0, coarsePointer: true })).toBe(true)
  })

  it("a desktop computer (no touch) is not", () => {
    expect(cameraAvailable({ hasCameraApi: true, touchPoints: 0, coarsePointer: false })).toBe(false)
  })

  it("no camera API is not, even on a phone", () => {
    expect(cameraAvailable({ hasCameraApi: false, touchPoints: 5, coarsePointer: true })).toBe(false)
  })

  it("the message is the agreed text", () => {
    expect(CAMERA_MESSAGE).toBe("Please open this on your phone and allow the camera to take photos.")
  })
})
