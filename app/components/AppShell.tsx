"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import {
  IconActivity,
  IconArrowDown,
  IconAlert,
  IconChevronRight,
  IconChevrons,
  IconCloudRain,
  IconCyclone,
  IconSun,
  IconTarget,
  IconCalendar,
  IconHash,
  IconClock,
  IconCompass,
  IconDatabase,
  IconDroplet,
  IconFile,
  IconFlow,
  IconLayers,
  IconLeaf,
  IconColumns,
  IconGrid,
  IconMap,
  IconMenu,
  IconPlay,
  IconSatellite,
  IconSearch,
  IconSettings,
  IconWaves,
  IconX,
} from "./icons";
import { OrbitGlobe3D } from "./OrbitGlobe3D";
import { ThemeToggle } from "./ThemeToggle";
import dynamic from "next/dynamic";
import { openFold } from "./ChapterFold";
import datasetManifest from "../data/dataset_manifest.json";
import { formatPeriod } from "../lib/formatPeriod";
import { waterSummary } from "../lib/waterSummary";
import { stateSummary } from "../lib/stateSummary";
import sensorsState from "../data/gw_sensors_state.json";
import { PageTransition } from "./PageTransition";
import { ChartReveal } from "./ChartReveal";
import { useWelcome } from "./welcome/WelcomeGate";
import { CREATOR_NAME } from "../lib/creator";
import { countEvent } from "../lib/visit-counter";
import { arrived } from "../lib/viewTransition";

const CommandPalette = dynamic(() => import("./CommandPalette").then(m => m.CommandPalette), { ssr: false });

type NavItem = { href: string; label: string; Icon: (props: React.SVGProps<SVGSVGElement>) => React.ReactNode; desc: string };

// The menu, grouped by the question an official brings to it. `desc` is the one-line explainer.
// Review Queue, Field-team register, Weekly digest and Reports are no longer listed: the
// field-teams list on This Week and the weekly digest do their jobs. Their pages still open.
const navGroups: Array<{ label: string; items: NavItem[] }> = [
  { label: "This week", items: [
      { href: "/", label: "Overview", Icon: IconLayers, desc: "Statewide summary and map. Select a mandal to see its evidence." },
      { href: "/changes", label: "This Week", Icon: IconCalendar, desc: "What moved since the previous weekly refresh: rain, soil, reservoirs, drought triggers, groundwater and the El Niño outlook, each with its own reading dates." },
      { href: "/readings", label: "Readings Day", Icon: IconActivity, desc: "The newest month of hand-read wells: what moved since the month before, whether the frozen forecasts held, and whether the sensors could stand in for the wells." },
      { href: "/map", label: "Mandal Map", Icon: IconMap, desc: "Full mandal/district map with status, rainfall and water-balance layers." },
      { href: "/garden", label: "Water Garden", Icon: IconLeaf, desc: "Every mandal as a sorghum plant whose roots reach its water table: full where the water stands above its usual for the month, drooping where it stands below. Every year on record, and a film." },
  ] },
  { label: "Watches", items: [
      { href: "/cyclones", label: "Cyclones", Icon: IconCyclone, desc: "Akvan's landfall from Himawari; Arnab, Murasu and Akvan: where the rain fell, where the water went, and whether the water table rose where it had room. Includes the archived storm tracks." },
      { href: "/monsoon", label: "Monsoon Watch", Icon: IconCloudRain, desc: "Is this season recharging? Measured per mandal against its own past seasons, with the ENSO state beside it." },
      { href: "/drought", label: "Drought Watch", Icon: IconSun, desc: "Every mandal through the national drought manual's triggers, with the declaration calendar. Not a declaration." },
  ] },
  { label: "Outlooks", items: [
      { href: "/summer", label: "Summer Outlook", Icon: IconArrowDown, desc: "Where the water table may stand by May, mandal by mandal, against each mandal's own deepest May on record." },
      { href: "/rabi", label: "Rabi Outlook", Icon: IconClock, desc: "What the rabi season starts with: reservoir storage, rainfed soil moisture and the northeast monsoon under El Niño." },
  ] },
  { label: "Farms", items: [
      { href: "/agriculture", label: "Agriculture & Water", Icon: IconLeaf, desc: "Crop-water planning lab and observed groundwater evidence. Not a field irrigation advisory." },
  ] },
  { label: "Places", items: [
      { href: "/districts", label: "Districts", Icon: IconGrid, desc: "District summaries, evidence and printable sheets." },
      { href: "/constituencies", label: "Constituencies", Icon: IconTarget, desc: "Groundwater, the State's latest well readings, the drought manual and rain, by assembly and parliamentary constituency." },
      { href: "/mandals", label: "Mandal Insights", Icon: IconCompass, desc: "Per-mandal deep dive: readings, satellite context, trend and agreement." },
  ] },
  // What to take into a meeting: the presenter for the screen, a sheet for each Collector. Both in Telugu too.
  { label: "For meetings", items: [
      { href: "/present", label: "Presenter", Icon: IconPlay, desc: "Eight steps to talk a meeting through, full screen, from the keyboard or a clicker; in English or Telugu." },
      { href: "/districts/sheets", label: "District sheets", Icon: IconFile, desc: "One A4 page for each district's Collector, as a page and a PDF, in English and Telugu; rebuilt every Monday." },
  ] },
];
/** Groups always shown open; the rest fold until one of their pages is open. */
const OPEN_GROUPS = new Set(["This week", "Farms", "For meetings"]);

// Evidence and tools: how the figures are made and the specialist views. Folded unless one is open.
const evidenceNav: NavItem[] = [
      { href: "/facts", label: "In Numbers", Icon: IconHash, desc: "The figures to quote, one sentence each, with source, date and link; rebuilt at every refresh." },
      { href: "/crystal", label: "Water Depth 3D", Icon: IconWaves, desc: "May depth since 2015, the latest month against its usual, and next May's outlook." },
      { href: "/compare", label: "Compare", Icon: IconColumns, desc: "Side-by-side comparison of any two mandals or districts." },

      { href: "/methodology", label: "Methodology", Icon: IconFlow, desc: "How fusion works and what each signal means." },
      { href: "/readiness", label: "Data Readiness", Icon: IconDatabase, desc: "Source periods, coverage and operational release gates." },
      { href: "/estimates", label: "Modelled Levels β", Icon: IconDroplet, desc: "Calculated mandal groundwater depth in metres with model bands." },
      { href: "/nasa", label: "NASA Signals", Icon: IconSatellite, desc: "Raw, unfused GRACE-DA satellite-model context with provenance." },
      { href: "/climate", label: "Climate & Balance", Icon: IconWaves, desc: "Rainfall in vs ET out: the water budget behind groundwater." },
      { href: "/scenario", label: "Scenario Lab", Icon: IconCloudRain, desc: "Monsoon what-if: dial rainfall up/down and watch who tips into deficit." },
      { href: "/irrigation", label: "AWARE Preview", Icon: IconLeaf, desc: "Monitor, review and field-verify preview + the AWARE export bridge." },
      { href: "/settings", label: "Workspace", Icon: IconSettings, desc: "Appearance, dataset edition and data policy." },
];

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** "2026-09-18T16:44:22+00:00" -> "18 Sep 2026". Deterministic, so server and client render alike. */
function formatDay(iso: string | null | undefined) {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso ?? "");
  return match ? `${Number(match[3])} ${MONTHS[Number(match[2]) - 1]} ${match[1]}` : "–";
}

// The weekly refresh runs every Monday; past this the published data is stale.
const REFRESH_OVERDUE_MS = 9 * 24 * 60 * 60 * 1000;
const { periods } = datasetManifest;

/** Every listed page, so an entry inside another (District sheets inside Districts) lights alone. */
const allPages = [...navGroups.flatMap(group => group.items), ...evidenceNav];
const allHrefs = allPages.map(item => item.href);

const isActive = (href: string, pathname: string) => href === "/" ? pathname === href
  : pathname.startsWith(href) && !allHrefs.some(other => other.length > href.length && other.startsWith(href) && pathname.startsWith(other));

function NavLink({ item, pathname }: { item: NavItem; pathname: string }) {
  const { href, label, Icon, desc } = item;
  const active = isActive(href, pathname);
  return (
    <Link className={`navItem ${active ? "active" : ""}`} href={href} prefetch={false} aria-label={label} title={`${label}: ${desc}`} aria-current={active ? "page" : undefined}>
      <span className="navIcon" aria-hidden="true">
        <Icon />
      </span>
      <span className="navLabel">{label}</span>
    </Link>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const showWelcome = useWelcome();
  const pathname = usePathname();
  const [compact, setCollapsed] = useState(false);
  const [phone, setPhone] = useState(false);
  const [navOpen, setNavOpen] = useState(false);
  const collapsed = compact && !phone;
  const [searchOpen, setSearchOpen] = useState(false);
  function openSearch() {
    setNavOpen(false);
    setSearchOpen(true);
  }
  useEffect(() => {
    const media = window.matchMedia("(max-width: 880px)");
    const update = () => {
      setPhone(media.matches);
      if (!media.matches) setNavOpen(false);
    };
    function shortcut(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setNavOpen(false);
        setSearchOpen(open => !open);
      }
    }
    update();
    media.addEventListener("change", update);
    window.addEventListener("keydown", shortcut);
    return () => {
      media.removeEventListener("change", update);
      window.removeEventListener("keydown", shortcut);
    };
  }, []);
  // The source dates fold to one line so the whole menu fits on a laptop screen;
  // a tall screen has room for both, so it opens there.
  const [statusOpen, setStatusOpen] = useState(false);
  useEffect(() => setStatusOpen(window.innerHeight >= 1050), []);
  const [overdue, setOverdue] = useState(false);
  const onEvidencePage = evidenceNav.some(item => pathname.startsWith(item.href));
  const [evidenceOpen, setEvidenceOpen] = useState(false);
  const [foldedPath, setFoldedPath] = useState<string | null>(null);
  const evidenceShown = evidenceOpen || (onEvidencePage && foldedPath !== pathname);

  useEffect(() => {
    try {
      const stored = window.localStorage.getItem("ap-groundwater-sidebar");
      if (stored) setCollapsed(stored === "collapsed");
      setEvidenceOpen(window.localStorage.getItem("ap-groundwater-evidence") === "open");
    } catch { /* storage unavailable: the defaults stand */ }
    // Checked against the viewer's clock after mount: the static page cannot know
    // how long ago it was built, and a missed refresh should be visible, not silent.
    setOverdue(Date.now() - Date.parse(periods.uiGenerationTimestamp) > REFRESH_OVERDUE_MS);
  }, []);

  useEffect(() => {
    const reveal = () => {
      let id = "";
      try { id = decodeURIComponent(window.location.hash.slice(1)); } catch { return; }
      const target = document.getElementById(id);
      if (!target) return;
      let parent: HTMLElement | null = target;
      while (parent) {
        if (parent instanceof HTMLDetailsElement) openFold(parent);
        parent = parent.parentElement;
      }
      target.scrollIntoView({ block: "start" });
    };
    const frame = requestAnimationFrame(reveal);
    window.addEventListener("hashchange", reveal);
    return () => { cancelAnimationFrame(frame); window.removeEventListener("hashchange", reveal); };
  }, [pathname]);

  // On phones the sidebar is an off-canvas drawer. Navigating should dismiss it,
  // or the new page loads hidden behind the still-open menu.
  useEffect(() => { setNavOpen(false); setFoldedPath(null); }, [pathname]);
  // A view transition into a new page waits for it to be in place (lib/viewTransition.ts).
  useEffect(() => arrived(), [pathname]);

  // Delegation also covers server-rendered PDF links and generated CSV/JSON
  // download anchors. Record only the action, never a filename or chosen place.
  useEffect(() => {
    const download = (event: MouseEvent) => {
      const link = event.target instanceof Element ? event.target.closest<HTMLAnchorElement>("a[download]") : null;
      if (!link) return;
      if (link.download.toLowerCase().endsWith(".pdf")) countEvent("report/pdf-download", "Report: requested a PDF download");
      else countEvent("report/download", "Report: started a data download");
    };
    const print = () => countEvent("report/print", "Report: opened the print dialog");
    document.addEventListener("click", download);
    window.addEventListener("beforeprint", print);
    return () => {
      document.removeEventListener("click", download);
      window.removeEventListener("beforeprint", print);
    };
  }, []);

  // While the drawer is open it owns the screen: Escape closes it, and the page
  // behind must not scroll under the overlay.
  useEffect(() => {
    if (!navOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setNavOpen(false);
    };
    const trigger = document.querySelector<HTMLElement>(".mobileNavBtn");
    document.querySelector<HTMLElement>(".sidebarCloseBtn")?.focus({ preventScroll: true });
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = previousOverflow;
      trigger?.focus({ preventScroll: true });
      window.removeEventListener("keydown", onKey);
    };
  }, [navOpen]);

  function toggleEvidence() {
    setFoldedPath(evidenceShown ? pathname : null);
    setEvidenceOpen(!evidenceShown);
    try { window.localStorage.setItem("ap-groundwater-evidence", evidenceShown ? "closed" : "open"); } catch { /* storage unavailable */ }
  }

  function toggleSidebar() {
    setCollapsed((current) => {
      const next = !current;
      try { window.localStorage.setItem("ap-groundwater-sidebar", next ? "collapsed" : "expanded"); } catch { /* session only */ }
      return next;
    });
  }

  return (
    <div className={`shell ${collapsed ? "shellCollapsed" : ""} ${navOpen ? "navOpen" : ""}`}>
      {/* Phone-only bar. The sidebar becomes a drawer below the breakpoint, so
          without this there would be no way to reach navigation. */}
      <a className="skipContent" href="#app-content">Skip to content</a>
      <header className="mobileBar">
        <button
          type="button"
          className="mobileNavBtn"
          onClick={() => setNavOpen(true)}
          aria-label="Open navigation menu"
          aria-expanded={navOpen}
          aria-controls="app-sidebar"
        >
          <IconMenu />
        </button>
        <Link href="/" className="mobileBrand">
          <span className="mobileBrandMark">
            <IconDroplet style={{ color: "#fff", width: 16, height: 16 }} />
          </span>
          <strong>AP Water Intelligence</strong>
        </Link>
        <button type="button" className="mobileSearch" aria-label="Search pages and places" onClick={openSearch}><IconSearch /></button>
      </header>

      {/* Dismiss layer. aria-hidden because Escape and the close button already
          give an accessible way out. */}
      <div
        className="navScrim"
        onClick={() => setNavOpen(false)}
        aria-hidden="true"
      />

      <aside className="sidebar" id="app-sidebar" inert={phone && !navOpen}
        onClick={event => { if ((event.target as Element).closest("a")) setNavOpen(false); }}>
        <button
          type="button"
          className="sidebarCloseBtn"
          onClick={() => setNavOpen(false)}
          aria-label="Close navigation menu"
        >
          <IconX />
        </button>
        <div className="sidebarBrand">
          <div className="brandMark">
            <IconDroplet style={{ color: "#fff" }} />
          </div>
          <div className="brandText">
            <strong>AP Water</strong>
            <span>Intelligence</span>
          </div>
        </div>

        <div className="sidebarUtils">
          <button
            className="utilBtn searchBtn"
            type="button"
            onClick={openSearch}
            title="Search (⌘K)"
            aria-label="Search"
          >
            <IconSearch />
            <span className="utilLabel">Search</span>
            <kbd className="utilKbd">⌘K</kbd>
          </button>
          <ThemeToggle collapsed={collapsed} />
        </div>

        <nav className="sidebarNav" aria-label="Primary">
          {navGroups.map(group => {
            const links = group.items.map(item => <NavLink key={item.href} item={item} pathname={pathname} />);
            return OPEN_GROUPS.has(group.label) ? <div className="navGroup" key={group.label}><div className="navGroupLabel"><span>{group.label}</span></div>{links}</div> :
              <details className="navGroup" key={`${group.label}-${pathname}`} open={collapsed || group.items.some(item => isActive(item.href, pathname))}>
                <summary aria-label={group.label} className="navGroupLabel navGroupToggle"><span>{group.label}</span><IconChevronRight /></summary>{links}
              </details>;
          })}

          <button type="button" className="navGroupLabel navGroupToggle" aria-label="Evidence & tools" aria-expanded={evidenceShown} onClick={toggleEvidence}>
            <span>Evidence &amp; tools</span>
            <IconChevronRight className={evidenceShown ? "navChevronOpen" : undefined} />
          </button>
          {evidenceShown ? evidenceNav.map(item => <NavLink key={item.href} item={item} pathname={pathname} />) : null}
        </nav>

        <div className="sidebarSpacer" />

        <button type="button" className="creatorCredit" onClick={showWelcome} title="Revisit the introduction">
          <span className="creatorMonogram" aria-hidden="true">py.</span>
          <span className="creatorCreditText"><small>An exploration by</small><strong>{CREATOR_NAME}</strong></span>
        </button>

        <div className={`sidebarStatus ${statusOpen ? "" : "statusFolded"}`}>
          <h4>Data status</h4>
          <button type="button" className={`statusLive ${overdue ? "statusOverdue" : ""}`} aria-expanded={statusOpen}
            onClick={() => setStatusOpen(open => !open)} title={statusOpen ? "Hide the source dates" : "Show each source's date"}>
            <span className="liveDot" />
            {overdue ? "Weekly update overdue" : "Weekly data"} · {formatDay(periods.uiGenerationTimestamp)}
            <span className="statusChevron" aria-hidden="true" />
          </button>
          <div className="statusFeed">
            <span className="feedDot" /> Monthly well readings · {formatPeriod(periods.latestObservationPeriod)}
          </div>
          <div className="statusFeed">
            <span className="feedDot" /> GRACE-DA fetched · {formatDay(periods.graceFetchDate)}
          </div>
          <div className="statusFeed">
            <span className="feedDot" /> CHIRPS rainfall · {formatPeriod(periods.rainfallValidPeriod)}
          </div>
          {waterSummary.rain ? (
            <div className="statusFeed">
              <span className="feedDot" /> Rain gauges · to {formatDay(waterSummary.rain.end)}
            </div>
          ) : null}
          {waterSummary.soil ? (
            <div className="statusFeed" data-stale={(waterSummary.soil.ageDays ?? 0) > 7 || undefined}
              title={(waterSummary.soil.ageDays ?? 0) > 7 ? `The portal's soil model has not published a newer run for ${waterSummary.soil.ageDays} days` : undefined}>
              <span className="feedDot" /> Soil moisture · {formatDay(waterSummary.soil.asOf)}{(waterSummary.soil.ageDays ?? 0) > 7 ? ", paused" : ""}
            </div>
          ) : null}
          {waterSummary.reservoirs ? (
            <div className="statusFeed">
              <span className="feedDot" /> Reservoirs · {formatDay(waterSummary.reservoirs.asOf)}
            </div>
          ) : null}
          {sensorsState.latestReading ? (
            <div className="statusFeed">
              <span className="feedDot" /> Sensors · {formatDay(sensorsState.latestReading)}
            </div>
          ) : null}
          {stateSummary.readingDates.last ? (
            <div className="statusFeed">
              <span className="feedDot" /> State wells (data lake) · {formatDay(stateSummary.readingDates.last)}
            </div>
          ) : null}
          {statusOpen ? <><Link className="sourceLedgerLink" href="/readiness/#sources" prefetch={false}>Check source updates →</Link><OrbitGlobe3D /></> : null}
        </div>

        <button
          className="sidebarCollapseBtn"
          type="button"
          onClick={toggleSidebar}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
        >
          <IconChevrons />
          <span className="collapseLabel">Collapse Sidebar</span>
        </button>
      </aside>

      <main id="app-content" className="main" tabIndex={-1} inert={navOpen}><ChartReveal /><PageTransition>{children}</PageTransition><footer className="appCreatorFooter"><span>AP Water Intelligence · Created by <strong>{CREATOR_NAME}</strong> · &copy; 2026</span><button type="button" onClick={showWelcome}>The story behind the project <span aria-hidden="true">↗</span></button></footer></main>
      {searchOpen && <CommandPalette pages={allPages} close={() => setSearchOpen(false)} />}
    </div>
  );
}
