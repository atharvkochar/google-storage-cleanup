"""Delete chosen Drive folders and/or extra copies of exact duplicates.

Dry run by default: prints what would be removed and changes nothing.

    python drive_cleanup.py --dedupe
    python drive_cleanup.py --folder "Old photos" --dedupe
    python drive_cleanup.py --folder "Old photos" --dedupe --account you@example.com --apply
    python drive_cleanup.py ... --apply --permanent   # also delete from Trash (cannot be undone)

Duplicates: the oldest copy in each set is kept. Only files the account owns are touched.
"""
import argparse
import sys
from collections import defaultdict

from googleapiclient.errors import HttpError

from common import get_service, human, require_account

SCOPES = ["https://www.googleapis.com/auth/drive"]
FOLDER = "application/vnd.google-apps.folder"


def list_owned(svc):
    fields = ("nextPageToken, files(id, name, mimeType, quotaBytesUsed, md5Checksum, "
              "parents, createdTime)")
    out, token = [], None
    while True:
        r = svc.files().list(q="'me' in owners and trashed = false", pageSize=1000,
                             fields=fields, pageToken=token).execute()
        out.extend(r.get("files", []))
        token = r.get("nextPageToken")
        if not token:
            return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", action="append", default=[], help="exact folder name to delete (repeatable)")
    ap.add_argument("--dedupe", action="store_true", help="remove extra copies of exact duplicates")
    ap.add_argument("--account", help="email of the account to change (required with --apply)")
    ap.add_argument("--apply", action="store_true", help="actually move items to Trash")
    ap.add_argument("--permanent", action="store_true", help="with --apply: also delete them from Trash")
    args = ap.parse_args()
    if not args.folder and not args.dedupe:
        ap.error("nothing to do: give --folder NAME and/or --dedupe")

    svc = get_service("drive", "v3", SCOPES, "drive_full.json")
    email = svc.about().get(fields="user(emailAddress)").execute()["user"]["emailAddress"]
    print(f"Signed in as: {email}")
    if args.apply:
        require_account(email, args.account)

    files = list_owned(svc)
    for f in files:
        f["bytes"] = int(f.get("quotaBytesUsed") or 0)
    by_id = {f["id"]: f for f in files}

    folders = []
    for name in args.folder:
        hits = [f for f in files if f["mimeType"] == FOLDER and f["name"] == name]
        if len(hits) > 1:
            sys.exit(f"{len(hits)} folders are named {name!r}; rename one first.")
        if not hits:
            print(f"Folder {name!r} not found - skipping.")
        folders += hits
    folder_ids = {f["id"] for f in folders}

    def inside(f):
        seen, stack = set(), list(f.get("parents") or [])
        while stack:
            p = stack.pop()
            if p in folder_ids:
                return True
            if p not in seen:
                seen.add(p)
                stack.extend((by_id.get(p) or {}).get("parents") or [])
        return False

    in_folders = [f for f in files if folder_ids and inside(f)]
    folder_bytes = sum(f["bytes"] for f in in_folders)
    for fo in folders:
        print(f"Folder {fo['name']!r}: will be removed with everything in it you own")
    if folders:
        print(f"  {len(in_folders)} items, {human(folder_bytes)}")

    extras = []
    if args.dedupe:
        groups = defaultdict(list)
        for f in files:
            if f.get("md5Checksum") and f["bytes"] and not inside(f):
                groups[f["md5Checksum"]].append(f)
        for g in groups.values():
            if len(g) > 1:
                g.sort(key=lambda f: f["createdTime"])
                extras.extend(g[1:])
        print(f"Duplicate extra copies: {len(extras)} files, {human(sum(f['bytes'] for f in extras))}")
        for f in extras:
            print(f"     {human(f['bytes']):>10}  {f['name']}")

    print(f"\nTotal: {human(folder_bytes + sum(f['bytes'] for f in extras))}")
    if not args.apply:
        print("\nDry run only - nothing changed. Add --account EMAIL --apply to go ahead.")
        return

    targets = folders + extras
    for f in targets:
        svc.files().update(fileId=f["id"], body={"trashed": True}).execute()
    print(f"Moved {len(targets)} items to Trash.")
    if args.permanent:
        failed = 0
        for f in targets:
            try:
                svc.files().delete(fileId=f["id"]).execute()
            except HttpError as e:
                failed += 1
                print(f"  could not delete {f['name']}: {e}")
        print(f"Permanently deleted {len(targets) - failed}, failed {failed}.")
    else:
        print("They can be restored from Drive Trash for 30 days.")


if __name__ == "__main__":
    main()
