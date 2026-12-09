import { afterEach, describe, expect, it, vi } from "vitest";
import { cameraAvailable, cameraConstraints, cameraErrorMessage, photoFileName } from "./camera";

afterEach(() => vi.unstubAllGlobals());

describe("camera helpers", () => {
  it("asks for the back camera first, on a phone", () => {
    expect(cameraConstraints()).toEqual({
      video: { facingMode: { ideal: "environment" }, width: { ideal: 1600 }, height: { ideal: 1600 } },
      audio: false,
    });
  });

  it("knows when the browser cannot open a camera", () => {
    vi.stubGlobal("navigator", {});
    expect(cameraAvailable()).toBe(false);
    vi.stubGlobal("navigator", { mediaDevices: { getUserMedia: () => Promise.resolve() } });
    expect(cameraAvailable()).toBe(true);
  });

  it("explains a camera problem in calm words, never a raw error name", () => {
    for (const name of ["NotAllowedError", "NotFoundError", "NotReadableError", "OverconstrainedError", "Weird"]) {
      const text = cameraErrorMessage({ name });
      expect(text).toMatch(/Upload photo/);
      expect(text).not.toMatch(/Error|denied|failed|fatal|danger|risky/i);
    }
    expect(cameraErrorMessage({ name: "NotAllowedError" })).toMatch(/allow camera access/i);
  });

  it("names the file by angle", () => {
    expect(photoFileName("front")).toBe("front-photo.jpg");
  });
});
