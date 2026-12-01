"""What the weekly refresh could not refresh, in a few lines a person can read.

The weekly run tolerates an optional step failing, and the APWRIMS and field-signal
fetchers keep a section's previous copy when its source misbehaves. All three are right
for the site, which should keep showing last week's dated figures rather than nothing.
All three were also silent: the field-signal fetcher kept the INGRES assessment for weeks
in November 2026 without a word. This prints one line per step that failed or section
that was kept, and nothing when all is well, so the workflow can open an issue only when
there is something to say.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RUN_LOG = os.path.join(HERE, "outputs", "weekly_run_log.json")
RECEIPTS = os.path.join(ROOT, "data", "refresh_receipts")
# Fetchers that keep a section's previous copy when its source fails, by the name a reader
# knows them by, and what each section is when its own name says too little.
KEEPERS = (("APWRIMS", "apwrims_context.json"), ("Field signals", "field_signals.json"))
SECTION_NAMES = {("Field signals", "assessment"): "assessment (INGRES)",
                 ("Field signals", "weather"): "weather (Open-Meteo)"}
# "kept" is a section a run chose not to fetch (fetch_field_signals.py --only), not a failure.
FINE = {"refreshed", "kept"}


def load(path):
    try:
        with open(path) as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def problems(run_log, receipts):
    """receipts: {source name: that fetcher's receipt}."""
    lines = []
    for step in (run_log or {}).get("steps", []):
        if not step.get("ok"):
            kind = "required" if step.get("required") else "optional"
            lines.append(f"- Step failed ({kind}): {step.get('step')} (exit {step.get('rc')}, {step.get('secs')} s)")
    for source, receipt in receipts.items():
        for name, status in ((receipt or {}).get("sections") or {}).items():
            if status.get("status") not in FINE:
                label = SECTION_NAMES.get((source, name), name)
                lines.append(f"- {source} {label}: {status.get('status')}: {status.get('error', 'no reason given')}")
    return lines


def main():
    receipts = {source: load(os.path.join(RECEIPTS, name)) for source, name in KEEPERS}
    lines = problems(load(RUN_LOG), receipts)
    if lines:
        print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
