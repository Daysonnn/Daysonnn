from datetime import date
from pathlib import Path
import unittest
from xml.etree import ElementTree as ET

from uptime import collect, pages, render, uptime, REPOS, HISTORY


def page(nodes, end=None):
    return {"nodes": nodes, "pageInfo": {"hasNextPage": end is not None, "endCursor": end}}


def repo(name, **changes):
    return dict(dict(id=name, name=name, isPrivate=False, isFork=False,
                     defaultBranchRef={"target": {"oid": "tip-" + name}}, stargazerCount=1), **changes)


def commit(oid, a, d, parents):
    return dict(oid=oid, additions=a, deletions=d, parents={"totalCount": parents})


class ProfileTest(unittest.TestCase):
    def test_public_scope_pagination_and_line_math(self):
        def api(q, v):
            if q == REPOS:
                r = ([repo("code"), repo("USER"), repo("fork", isFork=True)], "2") if not v["cursor"] else (
                    [repo("empty", defaultBranchRef=None), repo("private", isPrivate=True)], None)
                return {"user": {"id": "person", "followers": {"totalCount": 17},
                                 "repositories": page(*r)}}
            self.assertEqual(q, HISTORY)
            self.assertEqual((v["repo"], v["tip"], v["author"]), ("code", "tip-code", "person"))
            c = ([commit("a", 9, 3, 0), commit("b", 50, 40, 2)], "2") if not v["cursor"] else (
                [commit("c", 1, 15, 1), commit("a", 9, 3, 0)], None)
            return {"node": {"isPrivate": False, "object": {"history": page(*c)}}}
        self.assertEqual(collect("user", api), dict(repos=4, stars=4, followers=17, commits=2,
                                                   added=10, deleted=18, net=-8))

    def test_zero_and_empty_repos(self):
        stats = collect("n", lambda q, v: {"user": {"id": "u", "followers": {"totalCount": 0},
                                                    "repositories": page([])}})
        self.assertEqual(set(stats.values()), {0})

    def test_invalid_page_cannot_publish_partial_stats(self):
        with self.assertRaises(RuntimeError):
            list(pages(lambda cursor: page([], "same")))

    def test_disappearing_repo_aborts(self):
        def api(q, v):
            if q == REPOS:
                return {"user": {"id": "i", "followers": {"totalCount": 2},
                                 "repositories": page([repo("code")])}}
            return {"node": None}
        with self.assertRaises(RuntimeError):
            collect("n", api)

    def test_leap_year_and_anniversary(self):
        self.assertEqual(uptime(date(2000, 2, 29), date(2001, 2, 28)), "1 year, 0 months, 0 days")
        self.assertEqual(uptime(date(2000, 1, 31), date(2000, 3, 1)), "0 years, 1 month, 1 day")
        with self.assertRaises(ValueError):
            uptime(date(2000, 1, 1), date(1999, 1, 1))

    def test_real_card_idempotence_and_missing_target(self):
        svg = (Path(__file__).resolve().parents[1] / "ashot.svg").read_text(encoding="utf-8")
        stats = dict(repos=12, stars=15, followers=2, commits=1234, net=-222, added=2000, deleted=2222)
        out = render(svg, "2 years, 1 month, 5 days", stats)
        self.assertEqual(render(out, "2 years, 1 month, 5 days", stats), out)
        nodes = {e.get("id"):e for e in ET.fromstring(out).iter() if e.get("id")}
        self.assertEqual(nodes["added"].text, "2,000++")
        self.assertEqual(nodes["deleted"].text, "2,222--")
        self.assertEqual(nodes["net"].text, "-222")
        self.assertEqual(nodes["commits"].text, "1,234")
        with self.assertRaises(ValueError):
            render(svg.replace('id="followers"', 'id="missing"'), "age", stats)
