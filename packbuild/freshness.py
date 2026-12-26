"""How fresh each source of a release is, and the day it is due for review: placewise-data's
stale-data policy (stale-data.md in its docs).

Every source's research record (placewise-data `research/sources/<id>.md`) says in its front matter
how often its upstream publishes, and may say when a maintainer last looked:

    ---
    updates: annual
    reviewed: 2027-01-10
    ---

`updates` is one of UPDATES, as the record's own text supports it (`unknown` where it doesn't);
`curated` is placewise's own data, and only it. `reviewed` (optional) is the day a maintainer last
checked the upstream and found nothing newer to take. `python -m packbuild.sources check` checks both
(record_problems).

The day a source's data is of:

- `retrieved`: a downloaded source's newest locked input (sources.lock.json): the day its bytes were
  downloaded, not the day the publisher made them;
- `edited`: placewise's own data (packbuild.datasets.OWN), which nobody downloads: the day, in UTC,
  of the last placewise-data commit that changed its folders of `datasets/`, as of the checkout's
  HEAD. Unknown (None) outside a git checkout or while those folders have uncommitted changes.

`review_by` is the latest of `retrieved`, `edited` and `reviewed`, plus REVIEW_MONTHS[updates]: by
then a maintainer looks for newer data, and refreshes the source or records the review. None when
there is no date to count from. The release's coverage report carries all of it per source
(packbuild.release_coverage), and packbuild.quality's `review` check refuses a release with a source
past its day.
"""

import calendar
import datetime as dt
import os
import re
import subprocess
from pathlib import Path

from . import datasets, research

# what a record may say of how often its upstream publishes, and how many months after a source's
# date it is reviewed: the upstream's own cycle, but no sooner than 3 months (a release a month,
# a refresh a quarter at most) and no later than 12 (each source looked at once a year)
REVIEW_MONTHS = {
    "continuous": 3,  # a live database or service, edited all the time
    "daily": 3,
    "weekly": 3,
    "monthly": 3,
    "quarterly": 3,
    "semiannual": 6,
    "annual": 12,
    "multiyear": 12,  # a fixed cycle longer than a year: a census every 5 or 10 years
    "irregular": 12,  # new editions, at no stated interval
    "unknown": 12,  # the record gives no basis
    "curated": 12,  # placewise's own data: its cited facts are checked again
}
UPDATES = tuple(REVIEW_MONTHS)
CURATED, UNKNOWN = "curated", "unknown"
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_DATE = "--date=format-local:%Y-%m-%d"  # with TZ=UTC: the commit's day in UTC


def add_months(day, months):
    """`day` (YYYY-MM-DD) `months` later, on the last day of the month where it has fewer days."""
    d = dt.date.fromisoformat(day)
    year, month = divmod(d.month - 1 + months, 12)
    year, month = d.year + year, month + 1
    return dt.date(year, month, min(d.day, calendar.monthrange(year, month)[1])).isoformat()


def record(root, sid):
    """{"updates", "reviewed"} as source `sid`'s research record in the placewise-data checkout
    `root` gives them ({} without a record or front matter)."""
    path = Path(root) / "research" / "sources" / f"{sid}.md"
    meta = research.front_matter(path) if path.is_file() else {}
    return {k: meta[k] for k in ("updates", "reviewed") if meta.get(k)}


def entry(rec, retrieved=None, edited=None):
    """A source's dates in the coverage report: `retrieved`, `edited` (placewise's own data only),
    `reviewed` (when its record has one), `updates` and `review_by`."""
    out = {"retrieved": retrieved}
    if edited is not None:
        out["edited"] = edited
    if rec.get("reviewed"):
        out["reviewed"] = rec["reviewed"]
    updates = rec.get("updates") or UNKNOWN
    known = [d for d in (retrieved, edited, rec.get("reviewed")) if d]
    out["updates"] = updates
    out["review_by"] = add_months(max(known), REVIEW_MONTHS.get(updates, 12)) if known else None
    return out


def edited(data, folders):
    """The day (UTC) of the last commit of the checkout `data` that changed `datasets/<folder>` of
    `folders`; None outside a checkout, if none did, or while they have uncommitted changes."""
    paths = [f"datasets/{f}" for f in folders]
    env = {**os.environ, "TZ": "UTC"}
    try:
        if _git(data, env, "status", "--porcelain", "--", *paths):
            return None
        day = _git(data, env, "log", "-1", "--format=%cd", _DATE, "HEAD", "--", *paths)
    except (OSError, subprocess.CalledProcessError):
        return None
    return day or None


def _git(folder, env, *args):
    done = subprocess.run(
        ["git", "-C", str(folder), *args], check=True, capture_output=True, text=True, env=env
    )
    return done.stdout.strip()


def dates(data, ids, lock):
    """{id: entry()} of the source ids `ids`: from the placewise-data checkout `data` (its research
    records, and its git history for placewise's own data; None: neither) and sources.lock.json's
    entries `lock`."""
    retrieved = {}
    for e in lock:
        if e.get("retrieved"):
            retrieved[e["source"]] = max(retrieved.get(e["source"], ""), e["retrieved"])
    out = {}
    for sid in ids:
        rec = record(data, sid) if data is not None else {}
        folders = datasets.OWN.get(sid)
        day = edited(data, folders) if folders and data is not None else None
        out[sid] = entry(rec, retrieved.get(sid), day)
    return out


def overdue(sources, today):
    """[(id, why)] of the coverage report's `sources` past their review day on `today` (YYYY-MM-DD)."""
    out = []
    for sid, e in sorted(sources.items()):
        if e.get("review_by") and e["review_by"] < today:
            of = ", ".join(f"{k} {e[k]}" for k in ("retrieved", "edited", "reviewed") if e.get(k))
            out.append(
                (
                    sid,
                    f"due for review on {e['review_by']} (updates: {e.get('updates')}; {of}): refresh it, or "
                    f"record the review as `reviewed:` in placewise-data research/sources/{sid}.md",
                )
            )
    return out


def record_problems(root, ids):
    """What is wrong with the front matter of the research records of the source ids `ids`."""
    problems = []
    for sid in sorted(ids):
        where = f"research/sources/{sid}.md"
        rec = record(root, sid)
        updates = rec.get("updates")
        if updates is None:
            problems.append(f"{where}: no `updates:` (one of {', '.join(UPDATES)}) in its front matter")
        elif updates not in REVIEW_MONTHS:
            problems.append(f"{where}: updates {updates!r} is not one of {', '.join(UPDATES)}")
        elif sid in datasets.OWN and updates != CURATED:
            problems.append(f"{where}: placewise's own data says `updates: {CURATED}`")
        elif sid not in datasets.OWN and updates == CURATED:
            problems.append(f"{where}: only placewise's own data is {CURATED}")
        if "reviewed" in rec and not _DAY.fullmatch(rec["reviewed"]):
            problems.append(f"{where}: reviewed {rec['reviewed']!r} is not a YYYY-MM-DD date")
    return problems
