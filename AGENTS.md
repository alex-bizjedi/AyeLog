# AyeLog

## When asked to install from this repository

1. Use the owner-referenced release or checkout as staging, outside the destination. Check for an existing journal and configured location first. Reuse the owner's project if present. If an existing journal is elsewhere, confirm its location and connect it following README.md. Never create a competing copy.
2. With Python 3.12+ run `python3 install.py --project` on macOS or `python install.py --project` on Windows. The default destination is ~/AyeLog. Pass the requested private destination after --project if different. Use an empty folder outside Git and keep the checkout separate. If the runtime is unavailable, offer browser-only setup.
3. Check the printed dashboard path, Journal/onboarding.md and installed app/log.py paths. Use this same project for later logging. If authorized for cross-project use, install the current harness's private skill from the installed app using README.md. Otherwise stay in this project and explain the scope. Never change global instructions silently.
4. Give the owner the printed handoff in their language with a clickable local link to Journal/AyeLog.html. Say they can simply tell you what to log. Offer the interview now or **Try demo** first. Check onboarding.md on later interactions. Follow [the field guide](skills/ayelog/SKILL.md) to save and verify the answers.
5. Ask separately about automatic daily logging at 18:30, weekly improvement review on Fridays at 17:00, and Google Drive sync of Journal only. Confirm time zone, permitted source folders and scheduler capability. Use the recipes in README.md only for approved jobs, check for duplicates and verify registrations. If approved, help configure the owner's private sync client, wait for sync and confirm DRIVE.md is readable by folder ID. Keep app and local state off Drive. Report any steps still pending. Installation alone authorizes none of these options.

## Ongoing work

Read [the operating skill](skills/ayelog/SKILL.md). Check onboarding.md for the interview status. During ongoing work proactively reconcile meaningful results and friction before handoff. Use the same log across projects. For cross-project installation see [README.md](README.md).

When maintaining the application, use isolated disposable logs and state outside the repository. Never run setup or tests against an owner's data. Run `python -m unittest -v`. Keep all private data, generated dashboards, local paths and user-specific wiring outside the distributable project. Change the templates, then regenerate in a test log. Do not modify a user's historical entries to make tests pass.
