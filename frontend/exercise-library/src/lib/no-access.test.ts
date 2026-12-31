import { describe, expect, it } from "vitest";
import { noAccess } from "./no-access";

describe("the first screen without access (LIVE-D19)", () => {
  it("says who can help", () => {
    expect(noAccess({ status: 403 })?.title).toBe("Not part of your access");
    expect(noAccess({ status: 403 })?.text).toContain("Ask your admin");
  });
  it("a tool the clinic does not have: AV support, not the admin", () => {
    expect(noAccess({ status: 403, code: "PRODUCT_NOT_ENTITLED" })?.text).toContain("Contact AV support");
  });
  it.each([0, 404, 429, 500, 503])("status %s is a load error and keeps Try again", (status) =>
    expect(noAccess({ status })).toBeNull()
  );
  it.each(["WORKSPACE_SUSPENDED", "PASSWORD_CHANGE_REQUIRED", "TWO_STEP_SETUP_REQUIRED"])("%s has its own screen", (code) =>
    expect(noAccess({ status: 403, code })).toBeNull()
  );
});
