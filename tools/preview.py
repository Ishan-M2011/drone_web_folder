"""Small reproducible homepage example, first default development scenario."""

from flight_lab.research_api import run, TrialRequest, DATA, Setup
from flight_lab.core import save

if __name__ == "__main__":
    r = run(TrialRequest(research=False, config=Setup(n=10)))
    r["config"] = r["config"].model_dump(mode="json")
    for row in r["routes"]:
        row["samples"] = [
            {k: s[k] for k in ("position", "t", "yaw", "coverage", "footprint")}
            for s in row["samples"]
        ]
    save(DATA / "overview.json", r)
