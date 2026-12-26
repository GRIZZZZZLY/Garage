"""Адаптер формата задания. Ожидания доступны только внешней проверке."""

import json
from pathlib import Path
from garage.review import Observation, compare


def observation(row):
    return Observation(**{k: v for k, v in row.items() if k != "display_name"})


def results():
    for item in json.loads(
        Path("garage-3.4/qa/pairs.json").read_text(encoding="utf-8")
    ):
        d = compare(observation(item["before"]), observation(item["after"]))
        yield dict(
            id=item["id"],
            comparable=d.comparable,
            added=d.added,
            repeated=d.repeated,
            not_seen=d.not_seen,
        )


if __name__ == "__main__":
    Path("qa/3.4-pairs-results.json").write_text(
        json.dumps(list(results()), indent=2) + "\n", encoding="utf-8"
    )
