"""What the 60 m outcome screen can hide. Flagged readings remain unverified.

Repeat the candidate/direct comparison for otherwise eligible origins where
only the outcome failed the depth screen. Do not train with excluded readings
or release them as observed groundwater. This is a sensitivity check only.
"""
import json
import pandas as pd

from mandal_trial import BASE, ROOT, WORK, dataset, predict, tm
from score_mandal_trial import assess
from series_quality import history_carried_forward


def main():
    history = pd.read_csv(BASE / "apwrims/apwrims_gw_history.csv")
    history = history[(history.date >= tm.ROLL_START) & ~history.date.isin(history_carried_forward())
                      & (history.level_mbgl >= 60) & (history.level_mbgl < 200)]
    rows = dataset()
    original = pd.read_csv(WORK / "paired.csv")
    flagged = history[["mandal_uuid", "date", "level_mbgl"]].rename(
        columns={"mandal_uuid": "mkey", "date": "target_date", "level_mbgl": "flagged"})
    possible = rows[rows.target.isna()].merge(flagged, on=["mkey", "target_date"], validate="1:1")
    extra = []
    for quarter, block in original.groupby("quarter"):
        cases = possible[pd.PeriodIndex(possible.target_date, freq="M").asfreq("Q").astype(str) == quarter].copy()
        if cases.empty:
            continue
        through = min(block.lastTrainingTarget.min(), cases.date.min())
        train = rows[rows.target.notna() & (rows.target_date <= through)]
        cases["target"] = cases.flagged
        print(quarter, len(cases), through, flush=True)
        extra.append(predict(train, cases))
    add = pd.concat(extra, ignore_index=True)
    both = pd.concat([original, add], ignore_index=True)
    def compare(frame):
        return {k: assess(frame, k)["mae"] for k in ("cur", "direct", "candidate")}
    report = {"status": "screened outcomes, sensitivity only", "screened": len(history), "eligible": len(add),
              "screenedOnly": compare(add), "withScreened": compare(both), "withoutScreened": compare(original)}
    (ROOT / "reports/mandal_depth_sensitivity.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report)


if __name__ == "__main__":
    main()
