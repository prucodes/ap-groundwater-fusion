import context from "../data/nwdp_context.json";

type Entry = { months: number; canals: boolean; commandPct: number };
const index: Record<string, Entry> = context.mandals;

export const nwdp = context;
export function nwdpFor(id: string | null): Entry | undefined {
  return id ? index[id] : undefined;
}

export function footprint(pct: number) {
  if (pct === 0) return "None mapped";
  if (pct < 1) return "<1%";
  return pct > 99 && pct < 100 ? ">99%" : Math.round(pct) + "%";
}
