#!/usr/bin/env python3
# shorts_to_txt.py - Monitor trending YouTube Shorts, write to a .txt file.
#
# Default output: C:/Users/HaoHao/Desktop/results.txt
# Default interval: 10 seconds
# View filter: ONLY shorts with more than 10,000 views
# Queries: hashtags from techprevue.com/trending-youtube-hashtags/
#
# Usage:
#   python shorts_to_txt.py
#   python shorts_to_txt.py --once
#   python shorts_to_txt.py --interval 60
#   python shorts_to_txt.py --queries "#shorts,#viral,#fyp"
#
# Requires:  py -3.12 -m pip install yt-dlp

import argparse
import signal
import sys
import time
from datetime import datetime

try:
    import yt_dlp
except ImportError:
    sys.exit("Missing dependency. Run:  py -3.12 -m pip install yt-dlp")


# ---------- Defaults ----------
DEFAULT_OUTPUT = r"C:\Users\HaoHao\Desktop\results.txt"
DEFAULT_INTERVAL = 10
MIN_INTERVAL = 10
MIN_VIEWS = 10_000  # only keep shorts with >10K views

DEFAULT_QUERIES = (
    "#shorts,"
    "#shortsvideo,"
    "#shortsfeed,"
    "#trendingshorts,"
    "#viralshorts,"
    "#viral,"
    "#trending,"
    "#explore,"
    "#fyp,"
    "#foryou,"
    "#bestshorts"
)


# ---------- YouTube ----------

def search_youtube(query: str, limit: int) -> list[dict]:
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "skip_download": True,
        "ignoreerrors": True,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(f"ytsearch{limit}:{query}", download=False)
    except Exception as e:
        print(f"  search '{query}' failed: {e}", file=sys.stderr)
        return []
    return (info or {}).get("entries", []) or []


def normalize(entry: dict, query: str) -> dict | None:
    vid = entry.get("id")
    if not vid:
        return None

    # Must be 61 seconds or less (Shorts)
    dur = entry.get("duration") or 0
    if dur and dur > 61:
        return None

    # Must have more than 10,000 views
    views = int(entry.get("view_count") or 0)
    if views <= MIN_VIEWS:
        return None

    return {
        "video_id": vid,
        "title": (entry.get("title") or "").strip(),
        "channel": entry.get("uploader") or "-",
        "duration_sec": int(dur) if dur else 0,
        "views": views,
        "url": f"https://www.youtube.com/shorts/{vid}",
        "source_query": query,
    }


def fetch_all(queries: list[str], per_query: int) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for q in queries:
        for e in search_youtube(q, per_query):
            r = normalize(e, q)
            if r and r["video_id"] not in out:
                out[r["video_id"]] = r
    return out


# ---------- Formatting ----------

def fmt_views(n: int) -> str:
    if n >= 1_000_000_000:
        return f"{n/1_000_000_000:.2f}B"
    if n >= 1_000_000:
        return f"{n/1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n/1_000:.1f}K"
    return str(n)


def build_report(cycle: int, results: list[dict],
                 new_ids: set[str], deltas: dict[str, int]) -> str:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = [
        "=" * 78,
        f"  YOUTUBE SHORTS TRENDS  -  Poll #{cycle}",
        f"  Generated: {now}   |   Shorts found: {len(results)}"
        f"   |   New this poll: {len(new_ids)}",
        f"  Filter: > {fmt_views(MIN_VIEWS)} views",
        "=" * 78,
        "",
    ]

    if not results:
        lines.append(f"  (No shorts with >{fmt_views(MIN_VIEWS)} views found. "
                     "Try again in a minute.)")
        return "\n".join(lines) + "\n"

    ordered = sorted(
        results,
        key=lambda r: (
            r["video_id"] not in new_ids,
            -deltas.get(r["video_id"], 0),
            -r["views"],
        ),
    )

    for i, s in enumerate(ordered, 1):
        vid = s["video_id"]
        delta = deltas.get(vid, 0)
        is_new = vid in new_ids
        tag = "[NEW] " if is_new else "      "
        if is_new:
            delta_str = "   (first seen)"
        elif delta > 0:
            delta_str = f"   (+{fmt_views(delta)} since last poll)"
        else:
            delta_str = ""

        dur = f"{s['duration_sec']}s" if s["duration_sec"] else "?"
        lines.append(f"{tag}#{i:>2}  {s['title'][:70]}")
        lines.append(f"         Channel: {s['channel']}")
        lines.append(f"         Views:   {fmt_views(s['views'])}   "
                     f"Duration: {dur}   Query: {s['source_query']}"
                     f"{delta_str}")
        lines.append(f"         URL:     {s['url']}")
        lines.append("")

    top = sorted(
        ((deltas.get(r["video_id"], 0), r) for r in results),
        key=lambda x: -x[0],
    )[:5]
    top = [(d, r) for d, r in top if d > 0]
    if top:
        lines.append("-" * 78)
        lines.append("  FASTEST-GROWING RIGHT NOW")
        lines.append("-" * 78)
        for d, r in top:
            lines.append(f"  +{fmt_views(d):>8}   {r['title'][:58]}")
            lines.append(f"             {r['url']}")
        lines.append("")

    return "\n".join(lines) + "\n"


# ---------- Main loop ----------

def run(args) -> None:
    queries = [q.strip() for q in args.queries.split(",") if q.strip()]
    if not queries:
        sys.exit("No queries provided.")

    stopping = {"flag": False}

    def _stop(sig, frame):
        stopping["flag"] = True
        print("\nStopping...", file=sys.stderr)

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    last_views: dict[str, int] = {}
    cycle = 0

    print(f"Monitoring every {args.interval}s  |  {len(queries)} queries")
    print(f"   Filter: > {fmt_views(MIN_VIEWS)} views (hardcoded)")
    print(f"   Output: {args.output}")
    print(f"   Mode:   {'single snapshot' if args.once else 'continuous (Ctrl+C to stop)'}")
    print()

    while not stopping["flag"]:
        cycle += 1
        t0 = time.time()

        current = fetch_all(queries, args.per_query)
        new_ids: set[str] = set()
        deltas: dict[str, int] = {}

        for vid, rec in current.items():
            if vid in last_views:
                deltas[vid] = rec["views"] - last_views[vid]
            else:
                new_ids.add(vid)
            last_views[vid] = rec["views"]

        report = build_report(cycle, list(current.values()), new_ids, deltas)

        try:
            mode = "a" if args.append else "w"
            with open(args.output, mode, encoding="utf-8") as f:
                f.write(report)
        except Exception as e:
            print(f"  could not write '{args.output}': {e}", file=sys.stderr)

        print(f"Poll #{cycle} - {len(current)} shorts "
              f"({len(new_ids)} new) -> written to {args.output}")

        if args.once or stopping["flag"]:
            break

        wait = max(1, args.interval - (time.time() - t0))
        try:
            time.sleep(wait)
        except KeyboardInterrupt:
            break

    print(f"\nDone. Open with:  notepad \"{args.output}\"")


# ---------- CLI ----------

def main() -> None:
    p = argparse.ArgumentParser(
        description="Monitor trending YouTube Shorts (>10K views) -> .txt file."
    )
    p.add_argument("--output", default=DEFAULT_OUTPUT,
                   help=f"Output file path (default: {DEFAULT_OUTPUT})")
    p.add_argument("--queries", default=DEFAULT_QUERIES,
                   help="Comma-separated hashtags")
    p.add_argument("--interval", type=int, default=DEFAULT_INTERVAL,
                   help=f"Seconds between polls (default {DEFAULT_INTERVAL}, "
                        f"minimum {MIN_INTERVAL})")
    p.add_argument("--per-query", type=int, default=20,
                   help="Videos fetched per query (default 20)")
    p.add_argument("--once", action="store_true",
                   help="Do a single snapshot and exit")
    p.add_argument("--append", action="store_true",
                   help="Append to the file instead of overwriting")
    args = p.parse_args()

    if args.interval < MIN_INTERVAL and not args.once:
        sys.exit(f"Interval must be >= {MIN_INTERVAL}s (YouTube rate limits).")

    run(args)


if __name__ == "__main__":
    main()