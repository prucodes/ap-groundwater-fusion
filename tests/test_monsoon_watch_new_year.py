"""From January until June's readings open the next season, the Monsoon Watch reads the season
that closed. (From July 2027 June's rain must be in as well: test_monsoon_watch_season_opening.)

The watch used to take the newest month of readings as its season. January 2027's readings
(due early February) would then have asked for a May 2027 reading that cannot exist yet, the
build would have stopped, and the weekly refresh's tests with it. Found on 7 Dec 2026, ahead of
time, by simulating the months to come.
"""
import os
import sys

import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "phase3_levels"))

import build_monsoon_watch as watch  # noqa: E402


@pytest.mark.parametrize("columns, season", [
    ({"2026-05", "2026-10"}, (2026, 10)),                        # open: read at its newest month
    ({"2026-05", "2026-11", "2026-12", "2027-01"}, (2026, 12)),  # January: the closed season, at December
    ({"2026-05", "2026-11", "2027-01", "2027-05"}, (2026, 11)),  # a May reading alone opens nothing
    ({"2026-05", "2026-12", "2027-05", "2027-06"}, (2027, 6)),   # June's reading opens the next season
])
def test_the_season_read_is_the_newest_with_a_month_past_may(columns, season):
    assert watch.season_of(columns) == season


def test_without_a_may_reading_there_is_no_season():
    with pytest.raises(SystemExit):
        watch.season_of({"2027-01", "2027-02"})


def test_in_february_the_watch_reads_the_season_that_closed(monkeypatch):
    real = watch.build_frame

    def through_next_january(model_inputs=True):
        """The real readings, then each month to the next January as if read: 0.2 m deeper a month."""
        frame = real(model_inputs=model_inputs)
        last = frame.date.max()
        newer = []
        for step, month in enumerate(pd.period_range(last, f"{int(last[:4]) + 1}-01", freq="M")[1:], start=1):
            rows = frame[frame.date == last].copy()
            rows["date"] = str(month)
            rows["level_mbgl"] = rows.level_mbgl + 0.2 * step
            newer.append(rows)
        return pd.concat([frame, *newer], ignore_index=True)

    monkeypatch.setattr(watch, "build_frame", through_next_january)
    payload = watch.build()
    season = payload["season"]
    year = season["year"]
    assert season["newestReading"] == f"{year + 1}-01"
    assert season["latestMonth"] == f"{year}-12" and season["monthsElapsed"] == 7
    current = next(row for row in payload["trajectory"] if row["current"])
    assert current["year"] == year and current["points"][-1]["month"] == 12
    assert payload["recharge"]["rule"].startswith(f"May-to-{year}-12 ")
    # Rain still waiting is a month of the season being read, never one of the new year's.
    waiting = (payload["rainfall"] or {}).get("notYetPublished", [])
    assert all(month.startswith(f"{year}-") for month in waiting)
