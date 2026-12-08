"""In July the Monsoon Watch opens the new season only once June's rain is published.

APWRIMS posts June's readings in early July; CHIRPS posts June's rain about three weeks later.
A season opened on the readings alone had no rain to be read against: its rainfall section and
history came out empty, the post-monsoon card found no September to place, and in a simulation
of July 2027 eleven tests failed, which stops the weekly refresh. Found on 7 Dec 2026, ahead of
time, by simulating the months to come.

For those weeks the closed season stays and names the month it is waiting for. From June's rain
the new season is read at its newest month and drawn from its first, and the post-monsoon card
waits for September.
"""
import os
import sys

import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "phase3_levels"))

import build_monsoon_watch as watch  # noqa: E402

READ = {"2026-05", "2026-12", "2027-05", "2027-06"}


@pytest.mark.parametrize("readings, rain, season", [
    (READ, {"2026-06", "2027-05"}, (2026, 12)),             # June's readings in, its rain not yet
    (READ, {"2026-06", "2027-05", "2027-06"}, (2027, 6)),   # June's rain opens the season
    (READ | {"2027-07"}, {"2026-06", "2027-06"}, (2027, 7)),  # then it is read at its newest month
    (READ, None, (2027, 6)),                                # no rain record: the readings decide
    # A record without either June is broken, not late: the readings decide and the rain tests fail.
    (READ, set(), (2027, 6)),
])
def test_a_season_opens_with_its_june_rain(readings, rain, season):
    assert watch.season_of(readings, rain) == season


def carry_on(monkeypatch, tmp_path, rain_to):
    """The real record carried on to the next June: readings 0.2 m deeper a month, and each new
    month's rain copied from the same month a year before, to `rain_to` ("May" or "June")."""
    real = watch.build_frame
    read = real(model_inputs=False).date.max()
    # The first June after the newest reading.
    june = f"{int(read[:4]) + (int(read[5:7]) >= 6)}-06"

    def frame(model_inputs=True):
        table = real(model_inputs=model_inputs)
        newest = table.date.max()
        newer = []
        for step, month in enumerate(pd.period_range(newest, june, freq="M")[1:], start=1):
            rows = table[table.date == newest].copy()
            rows["date"] = str(month)
            rows["level_mbgl"] = rows.level_mbgl + 0.2 * step
            newer.append(rows)
        return pd.concat([table, *newer], ignore_index=True)

    last = f"{june[:4]}-{'05' if rain_to == 'May' else '06'}"
    tables = {path: pd.read_csv(path) for path in watch.history_paths()}
    rained = max(table.date.max() for table in tables.values())
    paths = []
    for path, table in tables.items():
        # Only the half of the record the refresh appends to grows, a month at a time, so a
        # month more than a year on copies one this loop has already added.
        if table.date.max() == rained:
            for month in pd.period_range(rained, last, freq="M")[1:]:
                rows = table[table.date == str(month - 12)].copy()
                rows["date"] = str(month)
                table = pd.concat([table, rows], ignore_index=True)
        copy = tmp_path / os.path.basename(path)
        table.to_csv(copy, index=False)
        paths.append(str(copy))
    monkeypatch.setattr(watch, "build_frame", frame)
    monkeypatch.setattr(watch, "history_paths", lambda: paths)
    return june


def test_until_junes_rain_the_closed_season_stays_and_says_why(monkeypatch, tmp_path):
    june = carry_on(monkeypatch, tmp_path, rain_to="May")
    payload = watch.build()
    season = payload["season"]
    closed = int(june[:4]) - 1
    assert (season["year"], season["latestMonth"]) == (closed, f"{closed}-12")
    assert season["newestReading"] == june and season["nextSeasonAwaitsRain"] == june
    # Every section stays, read over the closed season's whole monsoon.
    rain = payload["rainfall"]
    assert rain["months"] == "06-09" and rain["notYetPublished"] == []
    assert payload["rainfallHistory"]["months"] == "06-09"
    current = next(row for row in payload["trajectory"] if row["current"])
    assert current["year"] == closed and current["points"][-1]["month"] == 12


def test_junes_rain_opens_the_season_read_at_june(monkeypatch, tmp_path):
    june = carry_on(monkeypatch, tmp_path, rain_to="June")
    payload = watch.build()
    season = payload["season"]
    assert (season["year"], season["latestMonth"], season["monthsElapsed"]) == (int(june[:4]), june, 1)
    assert season["newestReading"] == june and season["nextSeasonAwaitsRain"] is None
    assert payload["recharge"]["rule"].startswith(f"May-to-{june} ")
    # One month of rain, and every charted year over the same month.
    rain = payload["rainfall"]
    assert rain["months"] == "06-06" and rain["notYetPublished"] == []
    assert payload["rainfallHistory"]["months"] == "06-06"
    # Drawn from its first month: May and June are already a line to read against the others.
    current = next(row for row in payload["trajectory"] if row["current"])
    assert current["year"] == season["year"]
    assert [point["month"] for point in current["points"]] == [5, 6]
    assert all(len(row["points"]) >= 3 for row in payload["trajectory"] if not row["current"])
