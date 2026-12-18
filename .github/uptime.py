import calendar
import json
import time
import urllib.error
import urllib.request
import os
import re
from xml.sax.saxutils import escape
from datetime import date, datetime, timedelta, timezone
from pathlib import Path


def uptime(born, today):
    if born > today:
        raise ValueError("Birth date is in the future")
    months = (today.year - born.year) * 12 + today.month - born.month

    def anniversary(n):
        year, month = divmod(born.month - 1 + n, 12)
        year += born.year
        month += 1
        return date(year, month, min(born.day, calendar.monthrange(year, month)[1]))

    if anniversary(months) > today:
        months -= 1
    days = (today - anniversary(months)).days
    values = (*divmod(months, 12), days)
    return ", ".join(f"{n} {unit}{'' if n == 1 else 's'}"
                     for n, unit in zip(values, ("year", "month", "day")))


REPOS = """query Repos($owner:String!, $cursor:String) {
  user(login:$owner) {
    id followers {totalCount}
    repositories(first:100, after:$cursor, privacy:PUBLIC, ownerAffiliations:[OWNER],
                 orderBy:{field:NAME,direction:ASC}) {
      pageInfo {hasNextPage endCursor}
      nodes {id name isFork isPrivate stargazerCount defaultBranchRef {target {oid}}}
    }
  }
}"""
HISTORY = """query History($repo:ID!, $tip:GitObjectID!, $author:ID!, $cursor:String) {
  node(id:$repo) { ... on Repository {
    isPrivate
    object(oid:$tip) { ... on Commit {
      history(first:100, after:$cursor, author:{id:$author}) {
        pageInfo {hasNextPage endCursor}
        nodes {oid additions deletions parents(first:1) {totalCount}}
      }
    }}
  }}
}"""


def github(query, variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": "Bearer " + os.environ["GITHUB_TOKEN"],
                 "Content-Type": "application/json", "User-Agent": "profile-stats"},
    )
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.load(resp)
            if data.get("errors"):
                errors = [e.get("type", "GraphQL error") for e in data["errors"]]
                raise RuntimeError(f"GitHub returned errors ({', '.join(errors)}); no partial update.")
            return data["data"]
        except urllib.error.HTTPError as error:
            if error.code not in {429, 500, 502, 503, 504} or attempt == 3:
                raise
            delay = error.headers.get("Retry-After", "")
            time.sleep(min(60, int(delay)) if delay.isdigit() else 2 ** attempt)
        except (urllib.error.URLError, TimeoutError):
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)


def pages(fetch):
    cursor, seen = None, set()
    while True:
        page = fetch(cursor)
        yield from page["nodes"]
        info = page["pageInfo"]
        if not info["hasNextPage"]:
            return
        cursor = info["endCursor"]
        if not cursor or cursor in seen:
            raise RuntimeError("Invalid pagination cursor; refusing a partial count.")
        seen.add(cursor)


def collect(owner, request=github):
    author, followers = None, None

    def repositories(cursor):
        nonlocal author, followers
        user = request(REPOS, {"owner": owner, "cursor": cursor})["user"]
        if author is None:
            author, followers = user["id"], user["followers"]["totalCount"]
        return user["repositories"]

    repos = {r["id"]: r for r in pages(repositories) if not r["isPrivate"]}
    commits = added = deleted = 0
    for repo in repos.values():
        ref = repo["defaultBranchRef"]
        if repo["isFork"] or repo["name"].casefold() == owner.casefold() or ref is None:
            continue
        def history(cursor):
            node = request(HISTORY, {"repo": repo["id"], "author": author,
                                    "tip": ref["target"]["oid"], "cursor": cursor})["node"]
            if not node or node["isPrivate"]:
                raise RuntimeError("Repository became unavailable; no partial update.")
            return node["object"]["history"]

        seen = set()
        for commit in pages(history):
            if commit["oid"] in seen or commit["parents"]["totalCount"] > 1:
                continue
            seen.add(commit["oid"])
            commits += 1
            added += commit["additions"]
            deleted += commit["deletions"]
    return dict(repos=len(repos), stars=sum(r["stargazerCount"] for r in repos.values()),
                followers=followers, commits=commits, added=added, deleted=deleted,
                net=added-deleted)


def render(svg, age, stats):
    values = {key: f"{v:,}" for key, v in stats.items()}
    values.update(uptime=age, added=values["added"] + "++", deleted=values["deleted"] + "--")
    for key, value in values.items():
        pattern = rf'(<text id="{key}"[^>]*>)[^<]*(</text>)'
        svg, count = re.subn(pattern, lambda m: m[1]+escape(value)+m[2], svg)
        if count != 1:
            raise ValueError(f"Expected one SVG field: {key}")
        if key in {"added", "deleted"}:
            continue
        # The dotted leaders must stop before right-aligned values as they grow.
        pattern = rf'(<path id="leader-{key}" d="M)([\d.]+)( [\d.]+ H)[\d.]+(")'
        right = 831 if key in {"repos", "commits", "net"} else 1248
        end = right - 12 - 12.7 * len(value)
        svg, count = re.subn(pattern, lambda m: f"{m[1]}{m[2]}{m[3]}{max(float(m[2]), end):.1f}{m[4]}", svg)
        if count != 1:
            raise ValueError(f"Expected one SVG leader: {key}")
    return svg


if __name__ == "__main__":
    try:
        born = datetime.strptime(os.environ["BIRTH_DATE"], "%d.%m.%Y").date()
    except (KeyError, ValueError):
        raise SystemExit("Set the Actions secret BIRTH_DATE in DD.MM.YYYY format.")
    today = datetime.now(timezone(timedelta(hours=3))).date()
    stats = collect(os.environ["GITHUB_REPOSITORY_OWNER"])
    card = Path(__file__).resolve().parents[1] / "ashot.svg"
    updated = render(card.read_text(encoding="utf-8"), uptime(born, today), stats)
    card.write_bytes(updated.encode("utf-8"))
    print("Public aggregate:", json.dumps(stats, sort_keys=True))
