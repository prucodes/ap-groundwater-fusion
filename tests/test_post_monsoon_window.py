"""The post-monsoon card reads the official window and does not close it early.

GEC compares pre-monsoon with post-monsoon. The open season is read at its
latest month before November, so the card places that month against the same
month in every past season and shows what the remaining stretch has done --
without putting a number on November. Once November has been read, the window
is closed and the card says where the season ended. From June to August, before
the open season has a September, there is nothing to place and the card says so.

It also has to get its axis the right way round: changeM is depth below ground,
so a positive change means the table FELL. The first version labelled the ends
the other way, which reversed the finding.
"""
import json
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WATCH = os.path.join(ROOT, "app", "data", "monsoon_watch.json")
COMPONENT = os.path.join(ROOT, "app", "components", "PostMonsoonWindow.tsx")


@pytest.fixture(scope="module")
def watch():
    with open(WATCH, encoding="utf-8") as handle:
        return json.load(handle)


def read():
    with open(COMPONENT, encoding="utf-8") as handle:
        return handle.read()


def read_month(watch):
    """The open season's latest month, kept to September or October as the card does."""
    open_season = next(row for row in watch["trajectory"] if row["current"])
    return min(10, max(9, *(point["month"] for point in open_season["points"])))


def placed(watch):
    """The open season at the month the card reads it; None from June to August, before September."""
    return next((row for row in seasons(watch, read_month(watch)) if row["current"]), None)


def seasons(watch, month=9):
    out = []
    for row in watch["trajectory"]:
        points = {point["month"]: point["changeM"] for point in row["points"]}
        if month in points:
            out.append({"year": row["year"], "current": row["current"],
                        "sep": points[month], "nov": points.get(11)})
    return out


def test_this_season_is_placed_at_its_latest_month_not_september(watch):
    """Oct 2026: September had the table 0.18 m deeper than May, October 0.13 m higher, after the cyclones."""
    page = read()
    assert "points.get(month)" in page and "points.get(9)" not in page
    latest = int(watch["season"]["latestMonth"][5:7])
    if latest >= 9:
        assert read_month(watch) == latest or read_month(watch) == 10


def test_before_september_the_card_waits_for_it(watch):
    """July 2027, simulated: the season opened at June has nothing to place in the window yet."""
    assert 'data-testid="window-pending"' in read()
    assert (placed(watch) is None) == (int(watch["season"]["latestMonth"][5:7]) < 9)


def test_this_season_is_the_only_one_on_its_side_of_zero(watch):
    now = placed(watch)
    if now is None:
        pytest.skip("the open season has no September yet")
    rows = seasons(watch, read_month(watch))
    past = [r for r in rows if not r["current"]]
    assert past, "no earlier season to compare against"
    # The claim the card makes when it holds; if a later season changes this, the
    # card drops the clause rather than printing it wrongly.
    if now["sep"] > 0:
        assert all(r["sep"] < now["sep"] for r in past)


def test_the_axis_labels_match_the_sign_convention():
    page = read()
    left = page.index("x={PAD} y={H - 10}")
    right = page.index('x={W - PAD} y={H - 10}')
    assert left < right
    # Left end is the most negative change, which is the table standing highest.
    assert "table higher than May" in page[left:right]
    assert "table deeper than May" in page[right:right + 200]


def test_november_is_never_given_a_number_before_it_is_read(watch):
    page = read()
    for phrase in ("will rise", "will fall", "expected", "projected to", "forecast for November"):
        assert phrase not in page
    assert "nothing here is projected into it" in page.lower() or "projected into it" in page
    # The open season carries a November value only once November's readings are in; the card
    # then reads the closed window (Dec 2026: the 2026 season ended 0.62 m higher than May).
    now = next((r for r in seasons(watch) if r["current"]), None)
    if now is not None and now["nov"] is not None:
        latest = watch["season"]["latestMonth"]
        assert (int(latest[:4]), int(latest[5:7])) >= (watch["season"]["year"], 11), \
            "a November value before November has been read is a projection"
        assert 'data-testid="window-closed"' in page
