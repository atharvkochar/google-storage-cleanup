# google-storage-cleanup

Find out what is filling a Google account's storage, then free it carefully.
Python scripts for **Google Drive** and **Gmail** that run on your own computer
against the official Google APIs. Nothing is sent anywhere else.

Every script that changes something is a **dry run by default**, only acts on the
account you name with `--account`, and moves things to **Trash** first so they can be
restored for 30 days.

| Script | What it does | Permission |
|---|---|---|
| `drive_usage.py` | Largest files and folders, space by type, exact duplicates, Trash size | read-only |
| `drive_cleanup.py` | Removes chosen folders and/or extra copies of duplicates (keeps the oldest) | Drive |
| `gmail_usage.py` | Sorts every large email into **KEEP / REVIEW / LIKELY JUNK** | read-only |
| `gmail_cleanup.py` | Moves LIKELY JUNK to Trash, with protection rules | modify |
| `gmail_empty_trash.py` | Permanently deletes only what `gmail_cleanup.py` trashed | full Gmail |

## How Gmail mail is sorted

Size alone isn't enough to decide what to delete: an offer letter can be bigger than a newsletter.
`gmail_usage.py` looks at every email above `--min-size` (default 500 KB) and labels it:

- **KEEP**: you replied in the conversation, you sent it, it's starred, or the subject
  mentions things like *offer, internship, contract, admission, scholarship, invoice,
  receipt, fee, visa, interview*. Never deleted by these scripts.
- **LIKELY JUNK**: Spam/Trash, Promotions/Social, mailing lists (has `List-Unsubscribe`),
  newsletters and no-reply senders, *and* none of the KEEP signs.
- **REVIEW**: everything else, such as mail from people you never replied to. Never deleted
  by these scripts; you decide.

Tip: star anything important before you start, since starred mail is always KEEP.

## Setup (once, about 5 minutes)

1. Install Python 3.9+ and the dependencies:
   ```
   pip install -r requirements.txt
   ```
2. In [Google Cloud Console](https://console.cloud.google.com/), create a project, then
   under **APIs & Services → Library** enable **Google Drive API** and/or **Gmail API**.
3. **APIs & Services → OAuth consent screen**: choose External, fill in the app name and your email,
   and add the account you want to clean up under **Test users**.
4. **APIs & Services → Credentials → Create credentials → OAuth client ID → Desktop app**,
   then download the JSON and save it as `credentials.json` in this folder.

On first run a browser opens: pick the account to clean up. Google warns that the app is
unverified because it is your own app in testing mode; choose **Advanced → Go to …**.
Sign-in tokens are saved in `.tokens/`, one per permission level.

## Usage

### Drive
```
python drive_usage.py                       # report -> output/drive_files.csv
python drive_cleanup.py --dedupe            # dry run
python drive_cleanup.py --folder "Old photos" --dedupe --account you@example.com --apply
#   add --permanent to also delete them from Drive Trash
```

### Gmail
```
python gmail_usage.py                       # sort -> output/gmail_large.csv (open it in a spreadsheet)

python gmail_cleanup.py --protect "scholarships@uni\.edu" --protect "international office"
#   dry run -> output/gmail_to_trash.csv; never touches the last 30 days (--days)

python gmail_cleanup.py --protect ... --account you@example.com --apply
#   moves LIKELY JUNK to Trash

python gmail_empty_trash.py --account you@example.com          # counts only
python gmail_empty_trash.py --account you@example.com --yes    # permanent, cannot be undone
```

`--protect` is a case-insensitive regex matched against the whole `From` header,
including the display name. That catches mail a department sends *via* a mailing list too.
Check `output/gmail_to_trash.csv` before using `--apply`.

## Things to know

- Workspace / Education accounts: the storage quota Google reports can be the whole
  organisation's shared pool. Check your own split at one.google.com/storage.
- Gmail rate-limits API reads; the report slows down and retries automatically, and
  warns if any email could not be read.
- `credentials.json`, `.tokens/` and `output/` are git-ignored: they contain secrets
  or your personal data. Never commit them.

## When you're done

1. Delete the `.tokens/` folder.
2. Remove the app's access at [myaccount.google.com/permissions](https://myaccount.google.com/permissions).
3. Optionally shut down the Cloud project (IAM & Admin → Settings → Shut down).

## License

MIT, see [LICENSE](LICENSE).
