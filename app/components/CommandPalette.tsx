"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { mandals, statusMeta, titleCase } from "../lib/data";
import { districtSlug } from "../lib/districtSlug";
import { IconFile, IconLayers, IconSearch, IconX } from "./icons";

type Destination = { label: string; href: string; desc: string };
type Item = Destination & { kind: "page" | "mandal" | "district"; color?: string };

// All primary destinations come from the navigation. Only secondary actions
// belong here, so a new watch or outlook automatically becomes searchable.
const EXTRA: Destination[] = [
  { label: "Field-team register", desc: "All mandals flagged for verification", href: "/changes/#field-teams" },
  { label: "Weekly digest", desc: "One-page summary and PDF", href: "/digest/" },
  { label: "Field report", desc: "Record a visit or collect shared reports", href: "/field-report/" },
  { label: "Field check pilot", desc: "Well verification plan and protocol", href: "/field-check/" },
  { label: "Field check sheet", desc: "Printable field protocol", href: "/field-check/sheet/" },
  { label: "This week in a minute", desc: "Weekly film and video downloads", href: "/weekly-film/" },
  { label: "Summer brief", desc: "Drinking water priorities and PDF", href: "/summer/brief/" },
  { label: "Technical brief", desc: "Project methods, maps and PDF", href: "/brief/" },
  { label: "Reports and downloads", desc: "CSV exports and evidence pack", href: "/readiness/#exports" },
  { label: "Source dates", desc: "Refresh status and data coverage", href: "/readiness/#sources" },
  { label: "Model Evidence Lab", desc: "Advanced measured-versus-model comparison", href: "/living-water-table" },
];
const normalise = (text: string) => text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();

export function CommandPalette({ pages, close }: { pages: Destination[]; close: () => void }) {
  const router = useRouter();
  const dialog = useRef<HTMLDialogElement>(null);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const items = useMemo(() => {
    const places = new Set(mandals.map(m => titleCase(m.district_name)));
    const index: Item[] = [
      ...[...pages, ...EXTRA].map(p => ({ ...p, kind: "page" as const })),
      ...Array.from(places, name => ({
        label: name, desc: "District sheet · English and Telugu", kind: "district" as const,
        href: `/districts/${districtSlug(name)}/sheet/`,
      })),
      ...mandals.map(m => ({
        label: titleCase(m.mandal_name), desc: `${titleCase(m.district_name)} · ${statusMeta(m.status_bucket).label}`,
        href: `/mandals/${m.id}/`, color: statusMeta(m.status_bucket).color, kind: "mandal" as const,
      })),
    ];
    return index.map(item => ({ item, name: normalise(item.label), words: normalise([item.label, item.desc, item.kind].join(" ")) }));
  }, [pages]);

  const results = useMemo(() => {
    const q = normalise(query);
    if (!q) return query.trim() ? [] : items.slice(0, 8);
    const terms = q.split(" ");
    const score = (name: string) => name === q ? 0 : name.startsWith(q) ? 1 : name.includes(q) ? 2 : 3;
    return items.filter(row => terms.every(t => row.words.includes(t)))
      .sort((a, b) => score(a.name) - score(b.name)).slice(0, 16);
  }, [query, items]);

  useEffect(() => {
    const el = dialog.current!;
    el.showModal();
    el.querySelector("input")?.focus();
    return () => el.close();
  }, []);
  useEffect(() => {
    dialog.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
  }, [active, query]);

  function go(item: Item) {
    close();
    router.push(item.href);
  }
  return (
    <dialog ref={dialog} className="cmdkPanel" aria-label="Search pages and places" onCancel={close}
      onClick={event => { if (event.target === event.currentTarget) close(); }}>
      <div className="cmdkInputRow">
        <IconSearch />
        <input className="cmdkInput" placeholder="Find a page or place" aria-label="Find a page or place"
          role="combobox" aria-expanded="true" aria-autocomplete="list" aria-controls="search-results"
          aria-activedescendant={results[active] ? `result-${active}` : undefined}
          value={query} onChange={e => { setQuery(e.target.value); setActive(0); }}
          onKeyDown={e => {
            if (!results.length || e.nativeEvent.isComposing) return;
            if (e.key === "ArrowDown" || e.key === "ArrowUp") {
              e.preventDefault();
              setActive(i => (i + (e.key === "ArrowDown" ? 1 : -1) + results.length) % results.length);
            } else if (e.key === "Enter") go(results[active].item);
          }} />
        <button type="button" className="cmdkClose" aria-label="Close search" onClick={close}><IconX /></button>
      </div>
      {!results.length && <div role="status" className="cmdkEmpty">No matches. Try a district name or a shorter spelling.</div>}
      <div className="cmdkList" id="search-results" role="listbox" aria-label="Search results">
        {results.map(({ item }, i) => (
          <button type="button" key={item.href} id={`result-${i}`} role="option" aria-selected={i === active} tabIndex={-1}
            className={`cmdkItem ${i === active ? "active" : ""}`} onClick={() => go(item)}>
            <span className="cmdkIcon" aria-hidden="true">
              {item.color ? <span className="cmdkDot" style={{ background: item.color }} /> : item.kind === "district" ? <IconFile /> : <IconLayers />}
            </span>
            <span className="cmdkText"><span className="cmdkLabel">{item.label}</span><span className="cmdkSub">{item.desc}</span></span>
            <span className="cmdkKind">{item.kind}</span>
          </button>
        ))}
      </div>
      <div className="cmdkFoot">
        <span><kbd className="cmdkKbd">↑</kbd><kbd className="cmdkKbd">↓</kbd> navigate</span>
        <span><kbd className="cmdkKbd">↵</kbd> open</span>
        <span><kbd className="cmdkKbd">Esc</kbd> close</span>
      </div>
    </dialog>
  );
}
