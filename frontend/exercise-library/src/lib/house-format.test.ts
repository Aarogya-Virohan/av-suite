import { describe, expect, it } from "vitest";
import { displayPhone, initialsOf } from "./house-format";

describe("initials as in the CRM (LIVE-E6)", () => {
  it.each([
    ["Zara Test Demo", "ZD"],
    ["Dr. Asha Rao", "AR"],
    ["Priya Das Gupta", "PG"],
    ["Mononym", "M"],
    ["  asha   rao ", "AR"],
    ["asha@clinic.in", "A"],
    ["", "?"],
    [null, "?"],
  ])("%s -> %s", (name, initials) => expect(initialsOf(name)).toBe(initials));
});

describe("phone as in the CRM (LIVE-E6)", () => {
  it.each(["+919876543210", "9876543210", "09876543210", "919876543210", "98765 43210", "+91 98765-43210"])(
    "%s",
    (stored) => expect(displayPhone(stored)).toBe("+91 98765 43210")
  );
  it.each(["+971501234567", "12345", "+911123456789", "unknown"])("%s stays as stored", (stored) =>
    expect(displayPhone(stored)).toBe(stored)
  );
  it("nothing for no number", () => expect(displayPhone(null)).toBe(""));
});
