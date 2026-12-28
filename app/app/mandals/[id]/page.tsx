import { notFound } from "next/navigation";
import { HeaderHero } from "../../../components/HeaderHero";
import { MandalDetail } from "../../../components/MandalDetail";
import { MovedTo } from "../../../components/MovedTo";
import { mandals, prototypeNotice } from "../../../lib/data";
import movedIds from "../../../data/mandal_moved_ids.json";

// Pages whose address changed when their outline was refiled to the right district.
const moved: Record<string, string> = movedIds.moved;

// Rendered on-demand (SSR). Pre-generating all ~640 mandal pages at build time
// pulls the 7 MB observation-series JSON into every render and overwhelms the
// build pod; on-demand rendering keeps the build fast and pages load per request.
//
// The static-export build (GitHub Pages, `npm run build:static`) has no server,
// so scripts/build-static.mjs rewrites this literal to "force-static" for that
// build only and generateStaticParams below emits every mandal page.
export const dynamic = "force-dynamic";

export async function generateStaticParams() {
  return [...mandals.map((m) => ({ id: m.id })), ...Object.keys(moved).map((id) => ({ id }))];
}

export default async function MandalDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const forward = moved[id] ? mandals.find((m) => m.id === moved[id]) : undefined;
  if (forward) {
    return <MovedTo href={`/mandals/${forward.id}/`} label={`${forward.mandal_name}, ${forward.district_name}`} notice={prototypeNotice} />;
  }
  const mandal = mandals.find((m) => m.id === id);
  if (!mandal) notFound();

  return (
    <div className="pageWrap">
      <HeaderHero title="Mandal Insights" subtitle="Compare the monthly mandal reading with individual wells and the outlook." showChips={false} variant="compact" />
      <MandalDetail mandal={mandal} />
    </div>
  );
}
