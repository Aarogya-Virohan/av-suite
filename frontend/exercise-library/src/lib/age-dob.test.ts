import { describe, expect, it } from "vitest";
import { AGE_OR_DOB_REQUIRED, ageDobBody, ageDobErrors, hasAgeDobError } from "./age-dob";

const now = new Date("2026-12-03T09:00:00Z");

describe("age or date of birth for a new patient (same rule as the API)", () => {
  it("needs at least one of the two", () => {
    expect(ageDobErrors("", "", now)).toEqual({ missing: AGE_OR_DOB_REQUIRED });
    expect(ageDobErrors("   ", "", now)).toEqual({ missing: AGE_OR_DOB_REQUIRED });
  });

  it("accepts either one, or both", () => {
    for (const [age, dob] of [["42", ""], ["", "1984-02-29"], ["0", ""], ["130", ""], ["42", "1984-02-29"]]) {
      expect(hasAgeDobError(ageDobErrors(age, dob, now))).toBe(false);
    }
  });

  it("refuses an age outside 0 to 130 or not a whole number", () => {
    for (const age of ["131", "-1", "4.5", "abc"]) expect(ageDobErrors(age, "", now).age).toBeTruthy();
  });

  it("checks the date of birth at the same edges as the server", () => {
    expect(ageDobErrors("", "2026-12-03", now).dob).toBeUndefined();
    expect(ageDobErrors("", "2026-12-04", now).dob).toBe("Date of birth cannot be in the future.");
    expect(ageDobErrors("", "1896-01-01", now).dob).toBeUndefined();
    expect(ageDobErrors("", "1895-12-31", now).dob).toBe("Date of birth is not valid.");
  });

  it("reports a bad value even when the other field is fine", () => {
    expect(ageDobErrors("42", "2030-01-01", now).dob).toBeTruthy();
    expect(ageDobErrors("200", "1984-01-01", now).age).toBeTruthy();
  });

  it("sends only what was filled, age as a number", () => {
    expect(ageDobBody(" 42 ", "")).toEqual({ age: 42 });
    expect(ageDobBody("", "1984-01-01")).toEqual({ date_of_birth: "1984-01-01" });
    expect(ageDobBody("0", "")).toEqual({ age: 0 });
  });
});
