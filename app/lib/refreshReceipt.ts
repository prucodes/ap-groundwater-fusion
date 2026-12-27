import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

// Read only on the server. A stale receipt, or a standalone build without
// repository receipts, cannot vouch for a successful download.
export function refreshReceipt(name: "field_signals" | "apwrims_context", generatedAt: string) {
  const fallback = { date: null, status: (_key: string) => "unverified" };
  try {
    const receipt = JSON.parse(readFileSync(resolve(process.cwd(), "../data/refresh_receipts", name + ".json"), "utf8"));
    if (receipt.checkedAt !== generatedAt) return fallback;
    const file = name === "field_signals" ? "field_signals.json" : "water_context.json";
    const hash = createHash("sha256").update(readFileSync(resolve(process.cwd(), "data", file))).digest("hex");
    if (receipt.outputSha256 !== hash) return fallback;
    return {
      date: generatedAt.slice(0, 10),
      status: (key: string): string => receipt.sections?.[key]?.status ?? "unverified",
    };
  } catch {
    return fallback;
  }
}
