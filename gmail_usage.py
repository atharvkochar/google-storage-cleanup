"""Read-only Gmail storage report. Changes nothing.

Scans every email larger than --min-size (default 500 KB), where most of the space
usually is, and sorts each one into:

  KEEP         you replied in the conversation, sent it, starred it, or the subject
               mentions offers, contracts, receipts, fees, interviews, etc.
  LIKELY JUNK  Spam/Trash, Promotions/Social, mailing lists, newsletters, no-reply senders
  REVIEW       everything else - you decide

Writes output/gmail_large.csv (class and reason for every email).

    python gmail_usage.py
    python gmail_usage.py --min-size 100k
"""
import argparse
import csv
import re
import time
from collections import defaultdict

from googleapiclient.errors import HttpError

from common import get_service, human, output_path

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]


KEEP_WORDS = re.compile(
    r"offer|intern|accept|selected|selection|congratulat|joining|appointment|contract|"
    r"agreement|admission|scholarship|certificate|transcript|grade ?card|marksheet|degree|"
    r"invoice|receipt|payment|fee|visa|passport|interview|onboarding|stipend|salary|"
    r"recommendation|lor\b|noc\b|bonafide|aadhaar|pan card|bank|loan|insurance",
    re.I)
NOREPLY = re.compile(r"no-?reply|newsletter|notifications?@|mailer|marketing|promo|news@|digest", re.I)


def classify(m, replied_threads):
    labels = m["labels"]
    if "SPAM" in labels or "TRASH" in labels:
        return "LIKELY JUNK", "in Spam/Trash"
    if m["thread"] in replied_threads:
        return "KEEP", "you replied in this conversation"
    if "SENT" in labels:
        return "KEEP", "sent by you"
    if "STARRED" in labels:
        return "KEEP", "starred"
    hit = KEEP_WORDS.search(m["subject"])
    if hit:
        return "KEEP", f"subject mentions '{hit.group(0)}'"
    if "CATEGORY_PROMOTIONS" in labels:
        return "LIKELY JUNK", "Promotions"
    if "CATEGORY_SOCIAL" in labels:
        return "LIKELY JUNK", "Social"
    if m["unsub"]:
        return "LIKELY JUNK", "newsletter/mailing list"
    if NOREPLY.search(m["from"]):
        return "LIKELY JUNK", "automated sender"
    return "REVIEW", "from a person/organisation, no reply"


def list_ids(svc, q, include_spam_trash=False):
    ids, token = [], None
    while True:
        r = svc.users().messages().list(userId="me", q=q, maxResults=500, pageToken=token,
                                        includeSpamTrash=include_spam_trash).execute()
        ids += [(m["id"], m["threadId"]) for m in r.get("messages", [])]
        token = r.get("nextPageToken")
        if not token:
            return ids


def fetch_meta(svc, ids):
    out = {}
    pending = list(ids)
    failed = {}
    delay = 1.0
    while pending:
        chunk, pending = pending[:20], pending[20:]
        retry = []

        def cb(rid, resp, exc):
            if exc is not None:
                failed[rid] = failed.get(rid, 0) + 1
                if failed[rid] <= 8:
                    retry.append(rid)
                else:
                    print(f"\n  giving up on {rid}: {exc}")
                return
            h = {x["name"].lower(): x["value"] for x in resp["payload"].get("headers", [])}
            out[rid] = {"size": resp.get("sizeEstimate", 0), "from": h.get("from", ""),
                        "subject": h.get("subject", ""), "date": h.get("date", ""),
                        "labels": resp.get("labelIds", []), "thread": resp.get("threadId"),
                        "unsub": bool(h.get("list-unsubscribe"))}

        batch = svc.new_batch_http_request(callback=cb)
        for i in chunk:
            batch.add(svc.users().messages().get(userId="me", id=i, format="metadata",
                                                 metadataHeaders=["From", "Subject", "Date",
                                                                  "List-Unsubscribe"],
                                                 fields="sizeEstimate,labelIds,threadId,payload/headers"),
                      request_id=i)
        batch.execute()
        if retry:
            delay = min(delay * 2, 30)      # rate-limited: back off
            pending = retry + pending
        else:
            delay = max(delay * 0.8, 0.5)
        time.sleep(delay)
        print(f"\r  read {len(out):,}/{len(ids):,} emails...", end="", flush=True)
    print()
    missing = len(ids) - len(out)
    if missing:
        print(f"  WARNING: {missing} emails could not be read and are not in this report")
    return out


def sender(addr):
    m = re.search(r"<([^>]+)>", addr)
    return (m.group(1) if m else addr).strip().lower()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--min-size", default="500k")
    ap.add_argument("--top", type=int, default=30)
    args = ap.parse_args()

    svc = get_service("gmail", "v1", SCOPES, "gmail_readonly.json")
    prof = svc.users().getProfile(userId="me").execute()
    print(f"\nAccount: {prof['emailAddress']}  ({prof['messagesTotal']:,} emails in total)")

    print(f"\nFinding emails larger than {args.min_size}...")
    ids = [i for i, _ in list_ids(svc, f"larger:{args.min_size}", include_spam_trash=True)]
    meta = fetch_meta(svc, ids)
    msgs = list(meta.items())
    total = sum(m["size"] for _, m in msgs)
    print(f"{len(msgs):,} emails larger than {args.min_size}, using {human(total)}")

    print("Finding conversations you replied in...")
    replied = {t for _, t in list_ids(svc, "in:sent")}
    for _, m in msgs:
        m["class"], m["reason"] = classify(m, replied)

    print("\nSORTED BY IMPORTANCE")
    print("=" * 60)
    for cls in ("KEEP", "REVIEW", "LIKELY JUNK"):
        s = [m for _, m in msgs if m["class"] == cls]
        print(f"{cls:12} {len(s):>6,} emails  {human(sum(m['size'] for m in s)):>12}")

    junk_senders = defaultdict(lambda: [0, 0])
    for _, m in msgs:
        if m["class"] == "LIKELY JUNK":
            junk_senders[sender(m["from"])][0] += m["size"]
            junk_senders[sender(m["from"])][1] += 1
    print("\nBiggest LIKELY JUNK senders")
    print("-" * 60)
    for s, (b, n) in sorted(junk_senders.items(), key=lambda kv: kv[1][0], reverse=True)[:20]:
        print(f"{human(b):>12}  {n:>5,} emails  {s}")

    print("\nLargest REVIEW emails (you decide)")
    print("-" * 60)
    rev = sorted((m for _, m in msgs if m["class"] == "REVIEW"), key=lambda m: m["size"], reverse=True)
    for m in rev[:20]:
        print(f"{human(m['size']):>12}  {sender(m['from'])[:30]:30}  {m['subject'][:60]}")

    for label, name in (("SPAM", "Spam"), ("TRASH", "Trash")):
        s = [m for _, m in msgs if label in m["labels"]]
        print(f"  of which in {name}: {len(s):,} emails, {human(sum(m['size'] for m in s))}")

    buckets = defaultdict(lambda: [0, 0])
    for _, m in msgs:
        for lab, name in (("CATEGORY_PROMOTIONS", "Promotions"), ("CATEGORY_SOCIAL", "Social"),
                          ("CATEGORY_UPDATES", "Updates"), ("CATEGORY_FORUMS", "Forums"),
                          ("SENT", "Sent by you")):
            if lab in m["labels"]:
                buckets[name][0] += m["size"]
                buckets[name][1] += 1
    print("\nBy category (large emails only)")
    print("-" * 60)
    for name, (b, n) in sorted(buckets.items(), key=lambda kv: kv[1][0], reverse=True):
        print(f"{human(b):>12}  {n:>6,} emails  {name}")

    by_sender = defaultdict(lambda: [0, 0])
    for _, m in msgs:
        s = sender(m["from"])
        by_sender[s][0] += m["size"]
        by_sender[s][1] += 1
    print(f"\nTop {args.top} senders by space used")
    print("-" * 60)
    for s, (b, n) in sorted(by_sender.items(), key=lambda kv: kv[1][0], reverse=True)[: args.top]:
        print(f"{human(b):>12}  {n:>5,} emails  {s}")

    print(f"\nTop {args.top} largest emails")
    print("-" * 60)
    for _, m in sorted(msgs, key=lambda x: x[1]["size"], reverse=True)[: args.top]:
        print(f"{human(m['size']):>12}  {sender(m['from'])[:30]:30}  {m['subject'][:60]}")

    by_year = defaultdict(int)
    for _, m in msgs:
        y = re.search(r"\b(19|20)\d\d\b", m["date"])
        by_year[y.group(0) if y else "?"] += m["size"]
    print("\nBy year")
    print("-" * 60)
    for y in sorted(by_year):
        print(f"{y:>6}  {human(by_year[y])}")

    out = output_path("gmail_large.csv")
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["class", "reason", "size_bytes", "size", "from", "subject", "date",
                    "labels", "id"])
        order = {"LIKELY JUNK": 0, "REVIEW": 1, "KEEP": 2}
        for i, m in sorted(msgs, key=lambda x: (order[x[1]["class"]], -x[1]["size"])):
            w.writerow([m["class"], m["reason"], m["size"], human(m["size"]), m["from"],
                        m["subject"], m["date"], " ".join(m["labels"]), i])
    print(f"\nFull list: {out}")


if __name__ == "__main__":
    main()
