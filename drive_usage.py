"""Read-only Google Drive storage report. Changes nothing.

Shows storage quota, the largest files and folders, space by file type, exact
duplicates and Trash size. Writes every file you own to output/drive_files.csv.

    python drive_usage.py
    python drive_usage.py --top 100
"""
import argparse
import csv
from collections import defaultdict

from common import get_service, human, output_path

SCOPES = ["https://www.googleapis.com/auth/drive.metadata.readonly"]
FOLDER = "application/vnd.google-apps.folder"


def list_owned(svc):
    fields = ("nextPageToken, files(id, name, mimeType, size, quotaBytesUsed, "
              "md5Checksum, parents, trashed, modifiedTime, webViewLink)")
    files, token = [], None
    while True:
        r = svc.files().list(q="'me' in owners", pageSize=1000, fields=fields,
                             pageToken=token, spaces="drive").execute()
        files.extend(r.get("files", []))
        token = r.get("nextPageToken")
        print(f"\r  fetched {len(files):,} items...", end="", flush=True)
        if not token:
            print()
            return files


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--top", type=int, default=40, help="how many of the largest files to show")
    args = ap.parse_args()

    svc = get_service("drive", "v3", SCOPES, "drive_readonly.json")
    about = svc.about().get(fields="user(emailAddress), storageQuota").execute()
    q = about["storageQuota"]
    limit, usage = int(q.get("limit", 0)), int(q.get("usage", 0))
    drive, trash = int(q.get("usageInDrive", 0)), int(q.get("usageInDriveTrash", 0))

    print(f"\nAccount: {about['user']['emailAddress']}")
    print("=" * 60)
    print(f"Drive (this account): {human(drive)}  (in Trash: {human(trash)})")
    print(f"Storage quota reported by Google: {human(usage)} of "
          f"{human(limit) if limit else 'unlimited'}")
    print("  For personal accounts, quota minus Drive is roughly Gmail + Photos.\n"
          "  For Workspace/Education accounts this can be the whole organisation's\n"
          "  shared pool - check one.google.com/storage for your own split.")

    print("\nListing files you own...")
    files = list_owned(svc)
    for f in files:
        f["bytes"] = int(f.get("quotaBytesUsed") or f.get("size") or 0)
    live = [f for f in files if not f.get("trashed")]
    trashed = [f for f in files if f.get("trashed")]

    print(f"\nTop {args.top} largest files (not in Trash)")
    print("-" * 60)
    for f in sorted(live, key=lambda f: f["bytes"], reverse=True)[: args.top]:
        print(f"{human(f['bytes']):>12}  {f['modifiedTime'][:10]}  {f['name']}")

    by_type = defaultdict(lambda: [0, 0])
    for f in live:
        t = f["mimeType"].split("/")[-1].replace("vnd.google-apps.", "google-")
        by_type[t][0] += f["bytes"]
        by_type[t][1] += 1
    print("\nSpace by file type")
    print("-" * 60)
    for t, (b, n) in sorted(by_type.items(), key=lambda kv: kv[1][0], reverse=True)[:15]:
        if b:
            print(f"{human(b):>12}  {n:>6,} files  {t}")

    by_id = {f["id"]: f for f in files}
    folder_total = defaultdict(int)
    for f in live:
        if f["mimeType"] == FOLDER or not f["bytes"]:
            continue
        seen, stack = set(), list(f.get("parents") or [])
        while stack:
            p = stack.pop()
            if p in seen:
                continue
            seen.add(p)
            folder_total[p] += f["bytes"]
            stack.extend((by_id.get(p) or {}).get("parents") or [])
    print("\nLargest folders (including subfolders)")
    print("-" * 60)
    named = [(by_id[i]["name"], b) for i, b in folder_total.items()
             if i in by_id and not by_id[i].get("trashed")]
    for name, b in sorted(named, key=lambda x: x[1], reverse=True)[:20]:
        print(f"{human(b):>12}  {name}")

    groups = defaultdict(list)
    for f in live:
        if f.get("md5Checksum") and f["bytes"]:
            groups[f["md5Checksum"]].append(f)
    dups = [g for g in groups.values() if len(g) > 1]
    wasted = sum(g[0]["bytes"] * (len(g) - 1) for g in dups)
    print(f"\nExact duplicates: {len(dups):,} sets, {human(wasted)} reclaimable")
    print("-" * 60)
    for g in sorted(dups, key=lambda g: g[0]["bytes"] * (len(g) - 1), reverse=True)[:15]:
        print(f"{human(g[0]['bytes'] * (len(g) - 1)):>12}  x{len(g)}  {g[0]['name']}")

    print(f"\nIn Trash: {len(trashed):,} files, {human(sum(f['bytes'] for f in trashed))}")

    out = output_path("drive_files.csv")
    dup_ids = {f["id"] for g in dups for f in g}
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["name", "bytes", "size", "type", "modified", "trashed", "duplicate", "link"])
        for f in sorted(files, key=lambda f: f["bytes"], reverse=True):
            w.writerow([f["name"], f["bytes"], human(f["bytes"]), f["mimeType"],
                        f["modifiedTime"][:10], f.get("trashed", False),
                        f["id"] in dup_ids, f.get("webViewLink", "")])
    print(f"\nFull list (sorted by size): {out}")


if __name__ == "__main__":
    main()
