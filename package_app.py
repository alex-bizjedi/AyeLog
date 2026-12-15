"""Produce a local release from an explicit list of public application files."""
from zipfile import ZipFile, ZIP_DEFLATED
import demo
import log

FILES = (
    '.gitignore', '.gitattributes', 'README.md', 'AGENTS.md', 'CLAUDE.md', 'GEMINI.md',
    'skills/ayelog/SKILL.md', 'skills/ayelog/folder.md', 'skills/ayelog/drive.md',
    'log.py', 'editor.py', 'install.py', 'Open-Editor.cmd',
    'index.html', 'welcome.html', 'browser.js', 'timeline.html', 'compose.html', 'theme.css', 'voyage.jpg',
    'demo.py', 'demo.html', 'test_ayelog.py', 'test_browser.cjs', 'package_app.py',
)


def package(target):
    example = demo.sample()
    if (log.APP / 'demo.html').read_text(encoding='utf-8') != example:
        raise ValueError('Refresh the fictional example with python demo.py first.')
    expected = log.render_page([], log.workstream_catalog('# Workstreams\n'), landing=True)
    if (log.APP / 'index.html').read_text(encoding='utf-8') != expected:
        raise ValueError('Refresh the welcome page with python demo.py first.')
    with ZipFile(target, 'w', compression=ZIP_DEFLATED) as archive:
        for name in FILES:
            source = log.APP / name
            if source.resolve() != source or not source.is_file():
                raise ValueError(f'Expected a regular release file: {name}')
            archive.writestr('AyeLog/' + name, source.read_bytes())
    print(target)


if __name__ == '__main__':
    log.run(lambda: package(log.APP / 'AyeLog.zip'))
