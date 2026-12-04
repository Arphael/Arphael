# Maintain your GitHub profile

This public repository must be named `Arphael/Arphael`. GitHub displays its root
`README.md` on your profile. All published content is in English.

## Automatic updates

The **Update profile** workflow runs daily at 09:23 UTC, manually, and when its
configuration or generators change on `main`. The first push starts generation.
Open **Actions > Update profile > Run workflow** to refresh it manually.

In **Settings > Actions > General**, allow GitHub Actions and read/write workflow
permissions. The workflow declares only `contents: write`. It uses GitHub's
automatic `GITHUB_TOKEN`; no personal access token or private repository access
is required. Never paste tokens into configuration, source files, or chat.

Until the first successful run, the activity image honestly displays **First sync
pending**. A failed API query or chart generation fails the workflow and preserves
the published assets. Review the failed step in Actions and rerun it.

## Edit personal information

Edit `profile.json`: name, location, role, biography, background, working stack,
experience, interests, current learning, languages, availability, and contact links.
Empty links and values beginning with `EDIT` are omitted. Use HTTPS or `mailto:`
links. Do not edit generated SVG files or the generated README directly.

`projects` accepts one to four real public `owner/repository` entries. Each may
have an English description. Only include public repositories that visitors can
verify. The selected project is AtelieRoot. Keep `case_studies` empty.
Use `experience` for confirmed skills and practical experience without disclosing
private project details or suggesting employment history.

The working stack is self-declared. GitHub's language chart reflects repository
primary languages grouped by commits; it is not a skill rating.

## Local generation and checks

Use Python 3.13 or newer and Node 24. From this directory:

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python scripts/generate.py --snapshot data/public-snapshot.json
.venv/Scripts/python scripts/publish.py
.venv/Scripts/python scripts/preview.py
.venv/Scripts/python -m unittest discover -s tests -v
node --test tests/calendar.test.mjs
python -m http.server 8765 --bind 127.0.0.1
```

Open `http://127.0.0.1:8765/preview.html`. Stop the server with Ctrl+C.
Omit `--snapshot` to request current public GitHub data. The snapshot is an offline
test fixture, not the source used by Actions. Full 3D generation runs in Actions
using the pinned upstream generator; local offline previews never invent activity.

Both light/dark themes and mobile layouts are selected with HTML `picture`.
On phones, radar and language panels are enlarged below the calendar.

## Recovery

Fix configuration errors and rerun the workflow. Generated files are committed
only when their bytes change. Only README and explicitly named SVG assets can be
published by the workflow. Dependencies and required notices are documented in
`THIRD_PARTY_NOTICES.md`.
