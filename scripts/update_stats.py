"""Refresh the solved counts and Codeforces rating in the README SVGs.

For each site the number shown is the highest of:
  1. the site's API (Codeforces, LeetCode, AtCoder)
  2. unique solution files in the Competitive-Programming-Solutions repo
  3. the last number saved in assets/stats.json
so a failed or wrong API answer can never lower a card.

Usage: python scripts/update_stats.py <path to solutions repo>
"""
import gzip
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

HANDLE = "rif__x43"
ASSETS = Path(__file__).resolve().parent.parent / "assets"
STATS = ASSETS / "stats.json"
FOLDERS = {
    "codeforces": "Codeforces",
    "leetcode": "LeetCode",
    "atcoder": "AtCoder",
    "cses": "CSES",
    "toph": "Toph",
}


def get_json(url, body=None, headers=None):
    """GET (or POST when body is given), with three tries."""
    data = json.dumps(body).encode() if body is not None else None
    head = {
        "User-Agent": f"github.com/rif-x43 profile stats ({HANDLE})",
        "Accept-Encoding": "gzip",
        "Content-Type": "application/json",
        **(headers or {}),
    }
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, data=data, headers=head)
            with urllib.request.urlopen(req, timeout=30) as res:
                raw = res.read()
                if res.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return json.loads(raw)
        except Exception:
            if attempt == 2:
                raise
            time.sleep(5)


def codeforces_solved():
    data = get_json(f"https://codeforces.com/api/user.status?handle={HANDLE}")
    return len({
        (s["problem"].get("contestId"), s["problem"]["index"])
        for s in data["result"]
        if s.get("verdict") == "OK"
    })


def codeforces_rating():
    data = get_json(f"https://codeforces.com/api/user.info?handles={HANDLE}")
    user = data["result"][0]
    return {"max_rating": int(user["maxRating"]), "max_rank": user["maxRank"].title()}


def leetcode_solved():
    query = (
        "query($u:String!){matchedUser(username:$u){"
        "submitStatsGlobal{acSubmissionNum{difficulty count}}}}"
    )
    data = get_json(
        "https://leetcode.com/graphql",
        {"query": query, "variables": {"u": HANDLE}},
        {"Referer": f"https://leetcode.com/u/{HANDLE}/"},
    )
    rows = data["data"]["matchedUser"]["submitStatsGlobal"]["acSubmissionNum"]
    return next(int(r["count"]) for r in rows if r["difficulty"] == "All")


def atcoder_solved():
    url = f"https://kenkoooo.com/atcoder/atcoder-api/v3/user/ac_rank?user={HANDLE}"
    return int(get_json(url)["count"])


APIS = {
    "codeforces": codeforces_solved,
    "leetcode": leetcode_solved,
    "atcoder": atcoder_solved,
}


def attempt(name, fn):
    try:
        return fn()
    except Exception as err:
        print(f"{name}: API failed ({type(err).__name__}: {err})")
        return None


def repo_solved(root, folder):
    """Unique solution files. The same problem filed under two divisions counts once."""
    return len({
        p.name for p in (root / folder).rglob("*")
        if p.is_file() and p.suffix.lower() != ".md"
    })


def replace_once(text, pattern, new, label):
    text, hits = re.subn(pattern, lambda m: m[1] + new + m[2], text, count=1)
    if not hits:
        raise SystemExit(f"{label}: could not find the text to update")
    return text


def edit(name, change):
    path = ASSETS / name
    old = path.read_text(encoding="utf-8")
    new = change(old)
    if new != old:
        path.write_text(new, encoding="utf-8", newline="")


def draw(stats):
    for site in FOLDERS:
        edit(f"{site}.svg", lambda s: replace_once(
            s, r'(<text[^>]*font-size="32"[^>]*>)\d+(</text>)',
            str(stats[site]["solved"]), f"{site}.svg"))

    cf = stats["codeforces"]
    edit("codeforces.svg", lambda s: replace_once(
        s, r"(>)Max \d+ · [^<]+(</text>)",
        f"Max {cf['max_rating']} · {cf['max_rank']}", "codeforces.svg rating"))
    edit("intro.svg", lambda s: draw_intro(
        s, f"Codeforces max {cf['max_rating']} ({cf['max_rank']})."))


def draw_intro(svg, line):
    """Update the first typed line, and the typing animation's width to match it."""
    start = svg.index('<clipPath id="c0">')
    end = svg.index("</g>", start)
    block = svg[start:end]
    old = re.search(r'textLength="(\d+)"', block)[1]
    width = round((len(line) + 2) * 6.4)
    block = block.replace(f'values="0;0;{old};{old}"', f'values="0;0;{width};{width}"')
    block = block.replace(f'textLength="{old}"', f'textLength="{width}"')
    old_x, new_x = int(old) + 40, width + 40
    block = block.replace(f'values="40;40;{old_x};{old_x}"', f'values="40;40;{new_x};{new_x}"')
    block = replace_once(block, r"(>&gt; )[^<]+(</text>)", line, "intro.svg")
    return svg[:start] + block + svg[end:]


def main():
    solutions = Path(sys.argv[1])
    saved = json.loads(STATS.read_text(encoding="utf-8"))
    stats = {}
    for site, folder in FOLDERS.items():
        found = {}
        if site in APIS:
            found["api"] = attempt(site, APIS[site])
        found["repo"] = repo_solved(solutions, folder)
        found["saved"] = saved[site]["solved"]
        # On a tie the first source wins: api, then repo, then saved.
        source = max((k for k in found if found[k] is not None), key=lambda k: found[k])
        stats[site] = {**saved[site], "solved": found[source], "source": source}
        print(f"{site}: {found} -> {found[source]} from {source}")

    stats["codeforces"].update(attempt("codeforces rating", codeforces_rating) or {})

    draw(stats)

    def numbers(d):
        return {k: {x: y for x, y in v.items() if x != "source"} for k, v in d.items()}

    if numbers(stats) != numbers(saved):
        STATS.write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
