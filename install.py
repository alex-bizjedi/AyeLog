"""Create a private AyeLog project or install its skill in a harness."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import log


PROJECT_GUIDE = """# AyeLog

This is the owner's private AyeLog project. The dashboard is Journal/AyeLog.html.
Read Journal/AGENTS.md, Journal/onboarding.md and Journal/AyeLog.md before using it.
Offer or resume an unfinished interview on the next owner interaction, even if entries exist.
Help with the requested task first. Log meaningful work proactively.

Use Python 3.12+ with app/log.py. Verify paths against this project's Journal folder
before writing. If the owner relocated it, use the confirmed absolute AYELOG_HOME.
Use app/README.md for skill installation and review jobs. Check existing jobs before
scheduling. Confirm each job and time zone with the owner. Only sync Journal with
explicit permission. Remote agents start with Journal/DRIVE.md.
"""


def project(destination):
    from package_app import FILES
    requested = Path(destination).expanduser()
    root = requested.resolve()
    app, journal = root / 'app', root / 'Journal'
    marker = root / log.PROJECT_MARKER
    if (log.linked(requested) or root.is_relative_to(log.APP)
            or any((p / '.git').exists() or (p / 'AyeLog.md').is_file() for p in (root, *root.parents))):
        raise ValueError('Choose a project outside the downloaded app, existing journals and Git repositories.')
    if log.state_root.is_relative_to(root):
        raise ValueError('Keep AYELOG_STATE outside the project.')
    root.mkdir(parents=True, exist_ok=True)
    existing = any(path.name.lower() not in ('desktop.ini', '.ds_store') for path in root.iterdir())
    if existing:
        if (log.linked(marker) or not marker.is_file()
                or marker.read_text(encoding='utf-8') != log.PROJECT_VERSION):
            raise ValueError('Choose an empty private project folder. Existing files were left alone.')
    else:
        for name in FILES:
            source = log.APP / name
            if source.resolve() != source or not source.is_file():
                raise ValueError(f'Missing or linked app file: {name}')
        app.mkdir()
        for name in FILES:
            target = app / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('xb') as handle:
                handle.write((log.APP / name).read_bytes())
        pointer = 'Read AGENTS.md and Journal/AGENTS.md before operating this private log.\n'
        for name, content in {'.gitignore': '*\n', 'AGENTS.md': PROJECT_GUIDE,
                              'CLAUDE.md': pointer, 'GEMINI.md': pointer,
                              log.PROJECT_MARKER: log.PROJECT_VERSION}.items():
            with (root / name).open('xb') as handle:
                handle.write(content.encode('utf-8'))
        env = dict(os.environ, AYELOG_HOME=str(journal), AYELOG_STATE=str(log.state_root))
        result = subprocess.run([sys.executable, app / 'log.py', 'init'], cwd=root, env=env,
                                capture_output=True, encoding='utf-8')
        if result.returncode:
            raise ValueError(result.stderr.strip() or 'Journal initialization failed.')

    # Never run code or rebuild an existing project just to repeat the handoff.
    page = journal / log.HTML_NAME
    required = [*(root / name for name in ('AGENTS.md', 'CLAUDE.md', 'GEMINI.md')),
                *(app / name for name in FILES),
                *(journal / name for name in log.folder_instructions()), journal / 'workstreams.md', page]
    for folder in ('entries', *log.BRIEF_FOLDERS, 'feedback'):
        path = journal / folder
        if path.resolve() != path or not path.is_dir():
            raise ValueError(f'Check incomplete project directory: {path}')
    for path in required:
        if path.resolve() != path or not path.is_file() or not path.stat().st_size:
            raise ValueError(f'Check incomplete project file: {path}. No existing files were replaced.')
    if any((app / name).read_bytes() != (log.APP / name).read_bytes() for name in FILES):
        raise ValueError('Installed app differs from this release. Review it before upgrading.')
    html = page.read_text(encoding='utf-8')
    if 'id="try-demo"' not in html or 'id="demo-document">' not in html:
        raise ValueError('Check the dashboard and rebuild it from the verified journal.')
    status = log.interview_status(journal)
    print(('Existing installation verified.' if existing else 'Installation successful.'),
          f'[Open AyeLog]({page.as_uri()})')
    print('Just tell me what to log, for example "Log our first sale today."')
    if status['offer']:
        verb = 'resume' if status['status'] == 'started' else 'start'
        print(f'Would you like to {verb} a short interview now to fill in your journal? '
              'You can also choose **Try demo** first and do the interview afterward.')
    if not existing:
        print('Which optional features would you like me to set up?')
        print('- Automatic daily logging at 18:30')
        print('- Weekly improvement review on Fridays at 17:00')
        print('- Private Google Drive sync for the Journal folder only')
        print('Drive agents can start with DRIVE.md. No jobs or sync were enabled.')
    print(f'\nDashboard file: {page}')


def install(root):
    log.check_log()
    root = Path(root).expanduser().resolve()
    target = root / 'ayelog' / 'SKILL.md'
    if (target.is_relative_to(log.APP) or target.is_relative_to(log.DATA)
            or any((p / '.git').exists() for p in (target.parent, *target.parents))):
        raise ValueError('Choose a private user skills folder outside Git, app and log.')
    if target.parent.is_symlink() or target.parent.is_junction() or target.is_symlink():
        raise ValueError('Choose a regular folder.')
    instructions = (log.APP / 'skills/ayelog/SKILL.md').read_text(encoding='utf-8')
    location = f"""# This owner's installation

App directory: {log.APP}
Set AYELOG_HOME to {log.DATA} and AYELOG_STATE to {log.state_root} for every local command.
Check paths before writing. Run scripts by absolute path using Python 3.12+.
If this machine cannot access those locations, use the Drive procedure below.
"""
    content = instructions.replace('# AyeLog field guide', location + '\n# AyeLog field guide')
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and target.read_text(encoding='utf-8') == content:
        print(f'Already installed: {target}')
        return
    with target.open('x', encoding='utf-8') as file:
        file.write(content)
    print(f'Installed: {target}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('skills_directory', nargs='?', type=Path, help='Private skills root of the receiving harness')
    parser.add_argument('--project', nargs='?', const=Path.home() / 'AyeLog', type=Path,
                        help='Create a standalone private project (default ~/AyeLog)')
    args = parser.parse_args()
    if bool(args.project) == bool(args.skills_directory):
        parser.error('Choose --project [directory] or a skills directory.')
    if args.project:
        project(args.project)
    else:
        install(args.skills_directory)


if __name__ == '__main__':
    log.run(main)
