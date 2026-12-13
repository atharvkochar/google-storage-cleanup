"""Move LIKELY JUNK emails (from output/gmail_large.csv) to Gmail Trash.

Run gmail_usage.py first. Only emails sorted as LIKELY JUNK are considered;
KEEP and REVIEW are never touched. Dry run by default.

Also protected:
  - anything received in the last --days days (default 30) or with an unreadable date
  - any email whose From header matches a --protect pattern (regex, case-insensitive)

Writes the exact list to output/gmail_to_trash.csv. Never empties Trash.

    python gmail_cleanup.py
    python gmail_cleanup.py --protect "scholarships@uni\\.edu" --protect "international office"
    python gmail_cleanup.py --protect ... --account you@example.com --apply
"""
import argparse
import csv
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from common import get_service, human, output_path, require_account

SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]


def select(rows, days, protect):
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    chosen = []
    skipped = {f"received in the last {days} days": 0, "matches --protect": 0, "unreadable date": 0}
    for r in rows:
        if r["class"] != "LIKELY JUNK":
            continue
        if protect and protect.search(r["from"]):
            skipped["matches --protect"] += 1
            continue
        try:
            d = parsedate_to_datetime(r["date"])
            if d.tzinfo is None:
                d = d.replace(tzinfo=timezone.utc)
        except Exception:
            skipped["unreadable date"] += 1
            continue
        if d >= cutoff:
            skipped[f"received in the last {days} days"] += 1
            continue
        chosen.append(r)
    return chosen, skipped


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=30, help="never touch mail newer than this (default 30)")
    ap.add_argument("--protect", action="append", default=[],
                    help="regex matched against the From header; matching mail is kept (repeatable)")
    ap.add_argument("--account", help="email of the account to change (required with --apply)")
    ap.add_argument("--apply", action="store_true", help="actually move the emails to Trash")
    args = ap.parse_args()

    src = output_path("gmail_large.csv")
    try:
        with open(src, encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
    except FileNotFoundError:
        sys.exit(f"{src} not found - run gmail_usage.py first.")
    protect = re.compile("|".join(f"(?:{p})" for p in args.protect), re.I) if args.protect else None

    chosen, skipped = select(rows, args.days, protect)
    total = sum(int(r["size_bytes"]) for r in chosen)
    print(f"Would move to Trash: {len(chosen):,} emails, {human(total)}")
    for k, v in skipped.items():
        print(f"  protected - {k}: {v}")
    print("\nLargest 25:")
    for r in sorted(chosen, key=lambda r: -int(r["size_bytes"]))[:25]:
        print(f"{r['size']:>10}  {r['date'][:16]:16}  {r['from'][:30]:30}  {r['subject'][:55]}")
    out = output_path("gmail_to_trash.csv")
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=rows[0].keys() if rows else ["id"])
        w.writeheader()
        w.writerows(chosen)
    print(f"\nFull list: {out}")

    if not args.apply:
        print("\nDry run only - nothing changed. Add --account EMAIL --apply to go ahead.")
        return

    svc = get_service("gmail", "v1", SCOPES, "gmail_modify.json")
    require_account(svc.users().getProfile(userId="me").execute()["emailAddress"], args.account)
    done = 0
    for r in chosen:
        for attempt in range(6):
            try:
                svc.users().messages().trash(userId="me", id=r["id"]).execute()
                done += 1
                break
            except Exception as e:
                if attempt == 5:
                    print(f"\n  failed: {r['subject'][:50]}: {e}")
                time.sleep(2 ** attempt)
        print(f"\r  trashed {done:,}/{len(chosen):,}", end="", flush=True)
    print(f"\nDone. {done:,} emails moved to Trash ({human(total)}). Trash was not emptied;"
          " restore anything from Gmail Trash within 30 days.")


if __name__ == "__main__":
    main()
