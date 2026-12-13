"""Permanently delete the emails gmail_cleanup.py moved to Trash. CANNOT be undone.

Only emails listed in output/gmail_to_trash.csv that are still in Trash are deleted:
anything you restored is skipped, and other mail in Trash is left alone.

    python gmail_empty_trash.py --account you@example.com            # shows counts only
    python gmail_empty_trash.py --account you@example.com --yes      # deletes
"""
import argparse
import csv
import sys

from common import get_service, output_path, require_account

SCOPES = ["https://mail.google.com/"]  # Gmail requires full access for permanent deletion


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--account", required=True, help="email of the account to change")
    ap.add_argument("--yes", action="store_true", help="really delete (otherwise only counts)")
    args = ap.parse_args()

    src = output_path("gmail_to_trash.csv")
    try:
        with open(src, encoding="utf-8") as fh:
            wanted = {r["id"] for r in csv.DictReader(fh)}
    except FileNotFoundError:
        sys.exit(f"{src} not found - run gmail_cleanup.py first.")

    svc = get_service("gmail", "v1", SCOPES, "gmail_full.json")
    require_account(svc.users().getProfile(userId="me").execute()["emailAddress"], args.account)

    in_trash, token = set(), None
    while True:
        r = svc.users().messages().list(userId="me", labelIds=["TRASH"], maxResults=500,
                                        pageToken=token, includeSpamTrash=True).execute()
        in_trash |= {m["id"] for m in r.get("messages", [])}
        token = r.get("nextPageToken")
        if not token:
            break

    targets = sorted(wanted & in_trash)
    print(f"Listed: {len(wanted):,}   still in Trash: {len(targets):,}   "
          f"skipped (restored or gone): {len(wanted) - len(targets):,}")
    print(f"Other emails in Trash, left alone: {len(in_trash - wanted):,}")
    if not args.yes:
        print("\nNothing deleted. Add --yes to permanently delete these.")
        return
    for i in range(0, len(targets), 1000):
        svc.users().messages().batchDelete(userId="me", body={"ids": targets[i:i + 1000]}).execute()
        print(f"  permanently deleted {min(i + 1000, len(targets)):,}/{len(targets):,}")
    print("Done.")


if __name__ == "__main__":
    main()
