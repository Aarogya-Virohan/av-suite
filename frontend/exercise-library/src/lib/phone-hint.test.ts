import { afterEach, describe, expect, it, vi } from "vitest";
import type { Patient } from "@/types/exercise";
import { patientsWithPhone, withPhone } from "./phone-hint";

const p = (id: string, phone: string | null): Patient => ({ id, first_name: id, last_name: "", phone });
const N = "9811122233";

afterEach(() => vi.useRealTimers());

describe("who already has this number (LIVE-B6)", () => {
  it("only the same number, however it is stored", () => {
    const all = [p("a", `+91${N}`), p("b", N), p("c", "098111 22233"), p("d", `+4${N}`), p("e", null), p("f", `${N}1`)];
    expect(withPhone(all, N).map((x) => x.id)).toEqual(["a", "b", "c"]);
  });

  it("asks the patient search once", async () => {
    const search = vi.fn(async () => ({ patients: [p("a", `+91${N}`)], total: 1 }));
    expect(await patientsWithPhone(search, N)).toHaveLength(1);
    expect(search).toHaveBeenCalledTimes(1);
    expect(search).toHaveBeenCalledWith(N, expect.anything());
  });

  it("a failed or refused search never blocks", async () => {
    expect(await patientsWithPhone(() => Promise.reject(new Error("403")), N)).toEqual([]);
  });

  it("a search without an answer is given up", async () => {
    vi.useFakeTimers();
    const found = patientsWithPhone(() => new Promise(() => {}), N);
    await vi.advanceTimersByTimeAsync(4000);
    expect(await found).toEqual([]);
  });
});
