import { describe, expect, it } from "vitest";
import type { Me } from "./api";
import { changeRefusal, refusalText } from "./rx-access";

const me = (edit?: string, id: string | undefined = "me"): Me => ({
  user: { id, email: "t@x.in" },
  clinic: null,
  capabilities: edit ? { "prescriptions.edit": edit } : {},
});

describe("who may change a saved prescription (LIVE-C3)", () => {
  it("own access: only what he made himself", () => {
    expect(changeRefusal(me("own"), { physio_id: "me" })).toBeNull();
    expect(changeRefusal(me("own"), { physio_id: "other" })).toBe("colleague");
  });
  it("access to all, as an admin has: every one", () => {
    expect(changeRefusal(me("all"), { physio_id: "other" })).toBeNull();
  });
  it("no access to change", () => {
    expect(changeRefusal(me("none"), { physio_id: "me" })).toBe("no-edit");
    expect(changeRefusal(me(), { physio_id: "me" })).toBe("no-edit");
  });
  it("the server decides while something is not known", () => {
    expect(changeRefusal(undefined, { physio_id: "other" })).toBeNull();
    expect(changeRefusal(null, { physio_id: "other" })).toBeNull();
    expect(changeRefusal(me("own"), undefined)).toBeNull();
    expect(changeRefusal(me("own"), {})).toBeNull();
    expect(changeRefusal({ ...me("own"), user: { email: "t@x.in" } }, { physio_id: "other" })).toBeNull();
  });
  it("a new prescription is offered only to who may make one", () => {
    expect(refusalText("colleague", true)).toContain("save your version as a new prescription");
    expect(refusalText("colleague", false)).not.toContain("new prescription");
  });
});
