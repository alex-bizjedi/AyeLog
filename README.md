# AyeLog

A private captain’s log for people running several ventures. Open one page to see where things stand, what needs a decision, what’s next and what changed. Follow an entry back to the evidence behind it. Your agent can keep the journal current as you work, and you can correct it yourself.

![AyeLog maritime illustration](voyage.jpg)

[Download AyeLog for macOS and Windows](https://github.com/alex-bizjedi/AyeLog/releases/latest/download/AyeLog.zip)

## Ask your agent to install AyeLog

> Install AyeLog from <GitHub repository URL> as my private local journal.

Your agent creates a local project and gives you a link to **Journal/AyeLog.html**. Open it to read the log or choose **Try demo**. For manual edits, click **Connect folder** and select that same **Journal** folder in desktop Chrome or Edge. You can also just tell the agent “Log that we shipped our first order today.”

The agent will offer a short interview to turn your goals, recent work, next steps and open decisions into your first entries and overview. Try the demo first if you like. Agents check **onboarding.md** next time, so you can pick up where you left off. You can skip the interview permanently.

You choose whether to enable daily logging at 18:30, a Friday improvement review at 17:00, and private Google Drive sync. Each requires your approval and a compatible scheduler or sync client. For logging from other projects, give your agent access to the journal and [install its skill](#give-agents-access-from-other-projects).

### For the installing agent

Follow [AGENTS.md](AGENTS.md). Use a temporary checkout of the referenced repository or an extracted release. The agent installer and command-line tools use Python 3.12+ and the standard library. On macOS, use `python3` in the commands below. On Windows, use `python`.

```sh
python3 install.py --project
```

The default destination is **~/AyeLog**. For another location append the path, for example `python install.py --project "~/Private/My Journal"`. Keep it outside Git and separate from the checkout. The installer copies the release into **app/**, creates **Journal/** and project instructions, verifies the files and prints an owner-ready handoff. Repeating the command checks an existing installation of the same version. It leaves unrelated folders and existing journals untouched.

Verify `python app/log.py paths` from the installed project. Give the owner the actual dashboard link and the options printed by the installer. To log an outcome, follow the [field guide](skills/ayelog/SKILL.md) and rebuild the dashboard. For a requested job use the [daily](#daily-wrap-up-at-1830) and [weekly](#weekly-improvement-discussion) recipes below. For Drive sync, select **Journal/** only and give authorized remote agents the folder ID and **DRIVE.md**.

## Start without an agent

Extract the download. Open [index.html](index.html) directly in **desktop Chrome or Edge** on macOS or Windows. On a Mac, use Finder’s **Open With** menu to select Chrome or Edge if Safari is your default. Click **Choose log folder**, select or create an empty private folder such as `~/AyeLog Journal`, and allow read/write access. To reopen a log, pick the same folder. The page works offline without Python, a terminal, a server or an account.

Choose a dedicated folder outside the app and outside Git. For Google Drive, pick a private, locally available synced folder. If you expect an existing journal, wait for sync and check that its files are present before choosing it. AyeLog leaves unrelated nonempty folders alone.

- In **Workstreams**, choose **Manage workstreams** to create your first project. Name it, describe its goal and save.
- **Set your course** writes the shared overview. **New entry** records a journal note, upcoming activity or open decision.
- **Refresh** loads changes made by hand or by an agent. **Switch folder** opens a different log. AyeLog checks for changed Markdown before saving. If you see a conflict, copy the draft, refresh and merge your changes.
- **AyeLog.html** in the selected folder is a private dashboard copy. Open it for offline reading. Use **Connect folder** to authorize edits. For the latest app version open index.html again and choose the existing folder. Browsers can ask for permission again. Cancelling leaves the current log selected.

Safari supports reading and the demo. To edit, open the file in current desktop Chrome or Edge. On a Mac, choose a dedicated folder within your home folder if Chrome or Edge rejects a protected location. Phone layouts support reading, and folder editing depends on the browser.

## Try the demo

Choose **Try demo** on the empty dashboard or in the footer of [index.html](index.html) or your journal. You can also open [demo.html](demo.html) directly after extraction. This read-only voyage follows Mira’s print studio, workshops and newsletter as of 16 May 2026. Open the gallery decision, follow the link to the 18 paid orders, then expand Evidence and Version history to see why the count changed. Try the horizontal timeline and search for the waiting list. **Exit demo** returns to the welcome page or your own dashboard. The demo works offline and never adds items to your journal or changes your review state.

## Instructions inside your folder

When you select a new or existing log, AyeLog adds any missing agent instructions. **AGENTS.md** explains how to work in this journal. **CLAUDE.md** and **GEMINI.md** point agents to the same instructions. **AyeLog.md** contains the complete guide, including how to update Markdown when only the log folder is available.

**DRIVE.md** explains remote access. **onboarding.md** records whether the interview is pending, deferred, started, completed or declined. It travels with the journal. AyeLog preserves existing instructions. To add the new files to an older journal, open the updated index.html and select that folder once. An agent still needs access to the folder. If it does not automatically load project instructions, ask it to read AyeLog.md and onboarding.md.

## Guided setup with an agent

Give your agent the folder you selected and the app location, then say

> Read AyeLog.md in my log folder. Interview me about my goals, ventures, recent work, evidence, next steps, pending choices and which folders to review per project. Populate this journal and brief, configure the agreed sources and review the baseline if local tools are available. Leave scheduling off for now.

## Reading and correcting the log

- **Current position** is the latest substantive brief. Expand workstreams or a choice to see supporting items. **Up next** prioritizes dated activities and Soon. Later stays in Upcoming. Check overdue plans before recording outcomes.
- Press **/** to search evidence as well as titles. Filter by workstream and category. Switch between List and Horizontal, compact, hybrid or full. Star important entries. Use arrows, Enter and Escape on the horizontal timeline. Today uses your browser’s local date.
- Open **Edit** to correct an item or turn a plan into a dated outcome. AyeLog keeps earlier wording with that item under **Version history**. For a resolved question, record the Decision and move the question’s Markdown to an archive folder outside decisions-ahead. For deletions, check related links first. Back up the log before bulk changes.
- You can edit UTF-8 Markdown by hand. See [the field guide](skills/ayelog/SKILL.md) for exact examples. Keep filenames stable and preserve any history block. Direct text edits do not create a version automatically. Choose **Refresh** in the connected dashboard after edits. Keep the whole journal private, including HTML, which embeds the journal, earlier versions and source references.

## Location and Drive

The log holds **AyeLog.md** (portable instructions), **workstreams.md**, **entries/**, **current-position/**, **decisions-ahead/**, **feedback/** and generated **AyeLog.html**. Only share access with trusted agents. Use one writing device at a time. Drive sync is not a distributed lock. Keep backups. The app has no cloud credentials or built-in Drive client.

**For Dot or another Drive connector** give it the private folder ID and access to read Markdown, and write only if desired. A short prompt is enough.

> Use my AyeLog journal in Drive folder `<folder ID>`. Start with DRIVE.md, onboarding.md and AyeLog.md. Log today’s confirmed outcomes and verify the saved files.

Require exact folder and file IDs, duplicate search before creation, a fresh version check before changes and read-back afterward. A read-only or incompatible connector can return a Markdown draft. After sync, refresh the connected dashboard or run the daily workflow locally. A Drive-only connector cannot inspect local repositories, rebuild HTML or acknowledge your local checkpoint.

## Optional tools for agents and automation

For scans, scheduled reviews, command-line builds or the optional local server, use Python 3.12+ with the standard library. Repository scans also need Git. The installed app defaults to the sibling **Journal/** folder. A standalone checkout defaults to ~/AyeLog-data. **AYELOG_HOME** overrides both. For browser-created or moved journals, set it to the absolute path of the selected folder for every harness, terminal and scheduled job. Confirm the location before writing. Local scopes, hashes, locks and prepared snapshots live under ~/.ayelog unless you set AYELOG_STATE. Keep this state local and outside Git.

```powershell
$env:AYELOG_HOME = 'G:\My Drive\Private\AyeLog'
python log.py paths
```

```sh
export AYELOG_HOME="$HOME/Private/AyeLog"
python3 log.py paths
```

Substitute your actual folder and Python command. If you move a journal, close all writers, back up and transfer the entire folder, then update the environment and reconfigure scopes. Use `python log.py build` for a fresh browser-readable snapshot after agent changes. For an optional loopback editor run `python editor.py` or Open-Editor.cmd with the same environment. Avoid simultaneous writers.

## Give agents access from other projects

The [reusable skill](skills/ayelog/SKILL.md) is plain Markdown. Run these commands from the installed **app/** directory or configure your browser-created log as described above. Check `python log.py paths` first. Use the private skills directory configured in your harness. These are example user-level destinations, with ~ expanded by the installer. If your installation uses a different location, substitute it.

| Harness | Run from the app directory |
| --- | --- |
| Codex | `python install.py "~/.agents/skills"` |
| Claude Code | `python install.py "~/.claude/skills"` |
| Antigravity | `python install.py "~/.gemini/antigravity/skills"` |
| Other skill loaders | `python install.py "/absolute/private/skills"` |

The installer writes only ayelog/SKILL.md there, including your private absolute locations. It refuses to overwrite a different skill. Restart or reload the harness, enable the skill and grant access to the app, log, local state and selected source folders. From an unrelated project ask the agent to read the skill and run the absolute log.py with `paths`. Check the expected journal before allowing updates. If there is no skill loader, point its persistent instructions to the field guide and the absolute locations. Add this to personal agent instructions or a private project rule for consistent proactive behavior:

> Use my installed ayelog skill for relevant work. Before handoff, check the existing journal and log significant supported outcomes, choices or plans on your own judgment. Preserve my wording, avoid duplicates, update affected summaries, capture friction and verify the result. If blocked, tell me what remains unsaved.

Keep private paths out of shared repositories. On upgrade or relocation compare the installed skill and AyeLog.md with the bundled version. Preserve local customizations, back up the copies, then refresh them and recheck paths. These copies are static. AyeLog does not start agents, monitor chat or register schedules by itself.

## Set up change detection

From your dashboard create workstreams or use the interview. Look up each UID after ## in workstreams.md. Run from the app directory, replacing the example UID and paths:

```sh
python log.py scope shop "/absolute/orders" "/absolute/store-repo"
python log.py paths
python log.py scan
```

Each scope command **replaces all roots for that UID**. Use `python log.py scope shop` to clear before removing it. Select narrow roots you authorize the agent to read. A repository root with .git uses Git to examine tracked and non-ignored untracked files, local branch, HEAD, new commits, staged and working changes without fetching. Select nested repositories or submodules separately. An ordinary folder hashes regular files including hidden files, even Git-ignored files inside nested checkouts. It skips linked paths, the log and active state folders, .git, node_modules, .venv, __pycache__, .pytest_cache and common desktop metadata. Avoid credentials and huge trees. Scans are read-only and report net differences, not every intermediate edit. A missing root stops review. Restore it or explicitly change scope. Review missing Git history manually against remaining evidence.

### Daily wrap-up at 18:30

Run the first review interactively. Treat existing files as context. For a capable agent scheduler, create a recurring task in this app directory, set the same environment and permissions, select the owner’s time zone and use daily 18:30 (five-field cron `30 18 * * *`). Set the following as its instructions:

> Read skills/ayelog/SKILL.md. Follow Daily wrap-up. Run python log.py scan --prepare. Review every log and project delta, reconcile with existing entries, plans and sources, preserve human edits and cite only verified progress. Refresh the brief, decisions and plans if affected. Skip unchanged entries and dates. Run python log.py build --reviewed TOKEN with the printed token, inspect the result, then python log.py ack TOKEN only on complete success. Report any gaps and leave failed scans unacknowledged.

Use one reviewer and one state directory. Acknowledgement covers the prepared inventory only. Changes made afterward, including the review’s own edits, are visible next time. Reconcile them without adding duplicates. An unchanged build preserves the existing file. Never schedule an unconditional acknowledgement. If your harness has no scheduler, use a calendar reminder to run the same prompt manually.

### Weekly improvement discussion

Suggested Friday 17:00 local time (cron `0 17 * * 5`). Use the same environment and this task:

> Follow the AyeLog improvement loop. Review feedback notes and recent activity for gaps, dissatisfaction and repeated blockers. Group related examples and count recurrences. Write a dated weekly report with proposed remedies, tradeoffs, success criteria and open actions. Discuss it with me. Record my decisions. Implement only approved changes within scope, test and document results. Check prior actions for recurrence. Leave proposals pending when I’m unavailable.

Run `python log.py feedback search "Missed a quote. Check supplier search."` to capture friction. Repeat the same topic for related incidents. Identical notes on the same local date are deduplicated. Run `python log.py feedback` to see counts and filenames by topic. The agent reviews these groups and proposes improvements. Alternatively, use this feedback format for an individual note in feedback/ with a unique dated filename. Keep context minimal. The agent can group these notes without a database.

```md
# Timeline search
Date: 2026-04-03
Signal: Owner needed two searches to find a supplier quote.
Impact: Missed the quote during review.
Check: Search by supplier finds the evidence on the first attempt.
Status: Proposed
```

## Verification and distribution

Run `python -m unittest -v` in the extracted app. With Playwright and Chrome installed, `node test_browser.cjs` tests the file-based flow using simulated picker grants backed by real disposable files. Set AYELOG_TEST_CHANNEL to msedge to use Edge. Native permission prompts require an interactive check.

Regenerate both index.html and demo.html after changing the templates, theme, field guide or scripts with `python demo.py`. Run `python package_app.py` to zip only application files. Extract before use. Review contents before sharing. Never distribute a personal log, an installed skill with private paths or generated personal HTML. Keep demo.html and README.md alongside the welcome page.
