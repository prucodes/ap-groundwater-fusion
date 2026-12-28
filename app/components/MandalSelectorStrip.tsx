"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { mandals, titleCase } from "../lib/data";
import { IconSearch } from "./icons";
import styles from "./MandalLevels.module.css";

// Render only a short list when requested. Districts distinguish namesakes.
// A blank search starts with other mandals in the selected district.
export function MandalSelectorStrip({ activeId }: { activeId: string }) {
  const [query, setQuery] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const district = mandals.find(m => m.id === activeId)?.district_name;
  const term = query.trim().toLowerCase();
  const results = mandals.filter(m => m.id !== activeId && (term
    ? (m.mandal_name + " " + m.district_name).toLowerCase().includes(term)
    : m.district_name === district));
  return <details className={styles.switcher} onToggle={event => {
    if (event.currentTarget.open) input.current?.focus();
    else setQuery("");
  }} onKeyDown={event => {
    if (event.key === "Escape") {
      event.currentTarget.open = false;
      event.currentTarget.querySelector("summary")?.focus();
    }
  }}>
    <summary><IconSearch /> Change mandal</summary>
    <input ref={input} type="search" placeholder="Mandal or district" aria-label="Mandal or district" value={query}
      onChange={event => setQuery(event.target.value)} />
    <small role="status">{term ? results.length ? `${results.length} matches` : "No other mandals match. Try a shorter name." : `Other mandals in ${titleCase(district ?? "")}`}</small>
    <div className={styles.results}>
      {results.map(m => <Link key={m.id} prefetch={false} href={`/mandals/${m.id}`}>
        {titleCase(m.mandal_name)} <small>{titleCase(m.district_name)}</small>
      </Link>)}
    </div>
  </details>;
}
