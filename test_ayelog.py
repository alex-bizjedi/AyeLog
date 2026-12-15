"""Run with python -m unittest -v. Every journal and repository is disposable."""
import base64
import contextlib
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import demo
import editor
import install
import log
import package_app


ENTRY = b"""---
date: 2026-03-16
kind: Finding
workstream: tea
---

# First tasting

Five guests tasted the blend.

## Evidence

Two preferred green tea.

### Sources

- **Note** Tasting sheet
  Table four
"""


class AyeLogTests(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.data = self.root / 'Private journal'
        self.state = self.root / 'state'
        self.env = dict(os.environ, AYELOG_HOME=str(self.data), AYELOG_STATE=str(self.state))
        stack.enter_context(patch.multiple(log, ROOT=self.data, OUTPUT=self.data, DATA=self.data,
                                          ENTRIES=self.data / 'entries', WORK=self.state,
                                          CONFIG=self.state / 'scopes.json', STATE=self.state / 'checkpoint.json',
                                          PENDING=self.state / 'pending', state_root=self.state))
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        log.initialize()
        self.html = self.data / 'AyeLog.html'
        self.item = log.ENTRIES / 'tea-tasting.md'

    def streams(self):
        items = [dict(uid=uid, name=uid.title(), owner='', description='') for uid in ('tea', 'cafe')]
        current = log.workstream_catalog()
        editor.save_workstreams(dict(items=items, revision=current['revision']))

    def entry(self):
        self.streams()
        log.append_item('entries', 'tea-tasting', ENTRY)

    def cli(self, *args, check=True):
        return subprocess.run([sys.executable, *args], env=self.env, cwd=self.root, capture_output=True,
                              encoding='utf-8', check=check)

    def test_log_folder_instructions(self):
        instructions = log.folder_instructions()
        self.assertEqual(set(instructions), {'AyeLog.md', 'AGENTS.md', 'CLAUDE.md', 'GEMINI.md',
                                             'DRIVE.md', 'onboarding.md'})
        for name, text in instructions.items():
            self.assertEqual((self.data / name).read_bytes(), text.encode('utf-8'))
        self.assertIn('Markdown-only procedure', instructions['AyeLog.md'])
        before = log.log_inventory()
        (self.data / 'AGENTS.md').write_bytes(b'Owner guidance')
        (self.data / 'GEMINI.md').unlink()
        log.initialize()
        self.assertEqual((self.data / 'AGENTS.md').read_bytes(), b'Owner guidance')
        self.assertIn('AyeLog.md', (self.data / 'GEMINI.md').read_text(encoding='utf-8'))
        self.assertEqual(before, log.log_inventory())

    def test_empty_and_demo(self):
        log.build()
        original = self.html.stat().st_mtime_ns
        log.initialize()
        log.build()
        self.assertEqual(original, self.html.stat().st_mtime_ns)
        text = self.html.read_text(encoding='utf-8')
        self.assertNotIn('First workstream', text)
        self.assertIn('id="manage-workstreams"', text)
        footer = text.split('<footer>')[1].split('</footer>')[0]
        self.assertIn('id="try-demo">Try demo</button> <a href="AyeLog.md">Agent guide</a>', footer)
        self.assertNotIn('Tideprint Studio', text)
        self.assertFalse(log.entry_files())
        before = log.log_inventory()
        raw = re.search(r'id="demo-document">([^<]+)', text)[1]
        example = base64.b64decode(raw).decode().replace('\r\n', '\n')
        self.assertEqual(example, demo.sample())
        for part in ('Fictional demo', 'Read only', '18 paid orders', '20 orders', 'Tideprint Studio',
                     'Sunday Workshops', 'The Harbour Letter', 'Exit demo', 'href="#map-sales"', 'data-when="Soon"'):
            self.assertIn(part, example)
        self.assertNotIn('id="compose"', example)
        self.assertEqual(before, log.log_inventory())
        self.assertFalse(log.STATE.exists())

    def test_history_and_conflicting_writers(self):
        self.entry()
        self.assertEqual(log.append_item('entries', 'tea-tasting', ENTRY), 'Already present')
        with self.assertRaises(FileExistsError):
            log.append_item('entries', 'tea-tasting', ENTRY.replace(b'Five', b'Six'))
        draft = self.root / 'draft.md'
        draft.write_bytes(ENTRY.replace(b'Five', b'Six'))
        revision = log.digest(self.item)
        editor.replace_entry('tea-tasting', draft, revision)
        with self.assertRaises(FileExistsError):
            editor.replace_entry('tea-tasting', draft, revision)
        self.item.write_bytes(self.item.read_bytes().replace(b'\n', b'\r\n'))
        actual = log.read_entry(self.item)
        self.assertEqual(actual['history'][0]['markdown'], ENTRY.decode())
        self.assertIn('Six', actual['summary'])
        request = editor.entry_for_edit(self.item)
        request.update(summary='Seven guests tasted the blend.')
        editor.save_entry(self.item, request)
        with self.assertRaises(FileExistsError):
            editor.save_entry(self.item, request)
        self.assertEqual(len(log.read_entry(self.item)['history']), 2)
        self.assertIn('human_edited', log.read_entry(self.item))

    def test_agenda_and_brief(self):
        self.entry()
        plan = dict(key='a'*24, mode='plan', category='Proposal', headline='More tea', body='Next batch',
                    stream='cafe', timing='Soon', source='Call')
        editor.create_item(plan)
        editor.create_item(dict(key='b'*24, mode='choice', headline='Raise prices?', body='Test demand'))
        editor.create_item(dict(key='c'*24, mode='overview', headline='Summary', body='A new blend'))
        text = self.html.read_text(encoding='utf-8')
        for part in ('Raise prices?', 'More tea', 'A new blend', 'data-when="Soon"'):
            self.assertIn(part, text)
        with self.assertRaises(ValueError):
            editor.create_item({**plan, 'mode': 'entry', 'key': 'd'*24})
        with self.assertRaises(ValueError):
            log.append_item('entries', 'timeline', ENTRY)
        with self.assertRaises(ValueError):
            log.append_item('entries', 'bad-stream', ENTRY.replace(b'tea\n', b'other\n'))
        with self.assertRaises(ValueError):
            log.append_item('entries', 'bad-link', ENTRY.replace(b'Tasting sheet', b'[File](../../private)'))

    def test_snapshot_and_log_changes(self):
        self.entry()
        folder = self.root / 'Tea'
        folder.mkdir()
        (folder / 'stock').write_text('one')
        (folder / 'gone').write_text('one')
        log.set_scope('tea', [folder])
        token = log.scan(True)['token']
        with self.assertRaises(ValueError):
            log.review(token, True)
        (folder / 'stock').write_text('two')
        (folder / 'gone').unlink()
        (folder / 'new').write_text('two')
        log.review(token)
        log.review(token, True)
        report = log.scan(True)
        change = report['workstreams']['tea'][str(folder)]
        self.assertEqual(change, dict(added=['new'], modified=['stock'], deleted=['gone']))
        token = report['token']
        log.review(token)
        (self.data / 'feedback' / 'case.md').write_text('Friction')
        with self.assertRaises(ValueError):
            log.review(token, True)
        self.assertIn('feedback/case.md', log.scan(False)['log']['added'])
        log.review(token)
        log.review(token, True)
        self.assertFalse(log.scan(False)['workstreams'])
        with self.assertRaises(FileNotFoundError):
            log.review(token, True)
        with self.assertRaises(ValueError):
            editor.save_workstreams(dict(items=[], revision=log.workstream_catalog()['revision']))
        folder.rename(self.root / 'missing')
        with self.assertRaises(ValueError):
            log.scan(True)

    def test_weekly_feedback(self):
        for note in ['Search missed a title', 'Search missed a title', 'Filter hid a decision']:
            log.feedback('search', note)
        log.feedback('onboarding', 'Setup instructions unclear')
        self.assertEqual(log.feedback()['search']['count'], 2)
        self.assertEqual(len([p for p in log.log_inventory() if p.startswith('feedback/')]), 3)
        self.assertFalse(log.entry_files())

    def test_tampering_and_build_failure(self):
        self.entry()
        token = log.scan(True)['token']
        (log.PENDING / (token + '.json')).write_text('{}')
        with self.assertRaises(ValueError):
            log.review(token)
        token = log.scan(True)['token']
        self.item.write_bytes(b'bad data')
        with self.assertRaises(ValueError):
            log.review(token)
        self.assertFalse(log.STATE.exists())

    @unittest.skipUnless(shutil.which('git'), 'Requires Git')
    def test_repo(self):
        self.streams()
        repo = self.root / 'repo'
        repo.mkdir()

        def git(*args):
            log.git(repo, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                    '-c', 'commit.gpgSign=false', *args)
        git('init')
        log.set_scope('cafe', [repo])
        token = log.scan(True)['token']
        log.review(token)
        log.review(token, True)
        (repo / 'menu').write_text('hot')
        git('add', 'menu')
        git('commit', '-m', 'Initial menu')
        (repo / 'menu').write_text('cold')
        report = log.scan(True)
        root = report['workstreams']['cafe'][str(repo)]
        self.assertIn('Initial menu', root['commits'][0])
        self.assertEqual(root['added'], ['menu'])
        self.assertEqual(root['working_changes']['added'], ['menu'])
        log.review(report['token'])
        log.review(report['token'], True)
        (repo / 'menu').unlink()
        self.assertEqual(log.scan(False)['workstreams']['cafe'][str(repo)]['deleted'], ['menu'])

    def test_agent_project_install_and_interview(self):
        release = self.root / 'release.zip'
        package_app.package(release)
        with ZipFile(release) as archive:
            archive.extractall(self.root)
        source = self.root / 'AyeLog'
        (source / '.git').mkdir()
        (source / 'secrets.txt').write_text('never copy')
        project = self.root / 'Owner project'
        project.mkdir()
        (project / '.DS_Store').write_bytes(b'metadata')
        journal = project / 'Journal'
        page = journal / 'AyeLog.html'
        command = (source / 'install.py', '--project', project)
        result = self.cli(*command)
        for part in ('Installation successful', page.as_uri(), 'tell me what to log', 'interview',
                     'Try demo', '18:30', 'Fridays', '17:00', 'Google Drive', 'DRIVE.md'):
            self.assertIn(part, result.stdout)
        self.assertFalse(self.html.exists())  # Ignore unrelated AYELOG_HOME during setup.
        self.assertFalse(list(project.rglob('.git')))
        self.assertFalse(list(project.rglob('secrets.txt')))
        self.assertIn('Journal/onboarding.md', (project / 'AGENTS.md').read_text(encoding='utf-8'))
        self.assertIn('conditional update', (journal / 'DRIVE.md').read_text(encoding='utf-8'))
        self.assertFalse(list((journal / 'entries').iterdir()))
        del self.env['AYELOG_HOME']
        cli = project / 'app/log.py'
        paths = json.loads(self.cli(cli, 'paths').stdout)
        self.assertEqual(Path(paths['log']), journal)
        self.assertEqual(paths['interview'], dict(status='pending', offer=True))
        self.assertFalse((Path(paths['state']) / 'checkpoint.json').exists())
        self.cli(cli, 'interview', 'deferred', '--expect', 'pending')
        self.assertTrue(json.loads(self.cli(cli, 'interview').stdout)['offer'])
        self.assertNotEqual(self.cli(cli, 'interview', 'completed', '--expect', 'pending', check=False).returncode, 0)
        self.cli(cli, 'interview', 'started', '--expect', 'deferred')
        self.assertIn('resume a short interview', self.cli(*command).stdout)
        self.streams()
        shutil.copyfile(self.data / 'workstreams.md', journal / 'workstreams.md')
        draft = self.root / 'draft.md'
        draft.write_bytes(ENTRY)
        self.cli(cli, 'append', 'entries', 'tea-tasting', draft)
        draft.write_bytes(b'---\norder: 1\ndate: 2026-03-16\nrelated: tea-tasting\n---\n\n# Summary\n\nWe tested tea.\n')
        self.cli(cli, 'append', 'current-position', 'position-summary', draft)
        self.cli(cli, 'build')
        self.assertIn('We tested tea.', page.read_text(encoding='utf-8'))
        self.assertIn('Five guests', self.cli(cli, 'read', 'tea-tasting').stdout)
        self.cli(cli, 'interview', 'completed', '--expect', 'started')
        snapshot = page.read_bytes()
        self.assertNotIn('interview', self.cli(*command).stdout)
        self.assertEqual(snapshot, page.read_bytes())
        self.assertFalse(json.loads(self.cli(cli, 'paths').stdout)['interview']['offer'])
        self.cli(project / 'app/install.py', self.root / 'skills')
        self.assertIn(str(journal), (self.root / 'skills/ayelog/SKILL.md').read_text(encoding='utf-8'))

    def test_protect_existing_folder_and_status(self):
        before = set(self.data.iterdir())
        self.assertNotEqual(self.cli(log.APP / 'install.py', '--project', self.data, check=False).returncode, 0)
        self.assertEqual(before, set(self.data.iterdir()))
        status = self.data / 'onboarding.md'
        status.write_bytes(b'# Local note\r\ninterview: pending\r\n')
        self.assertFalse(log.interview_status(self.data, 'declined', 'pending')['offer'])
        log.initialize()
        self.assertEqual(status.read_bytes(), b'# Local note\r\ninterview: declined\r\n')
        status.write_bytes(b'interview: unknown\n')
        with self.assertRaises(ValueError):
            log.interview_status(self.data, 'pending', 'unknown')
        self.assertEqual(status.read_bytes(), b'interview: unknown\n')

    def test_initialize_folder_with_finder_metadata(self):
        destination = self.root / 'Finder journal'
        destination.mkdir()
        metadata = destination / '.DS_Store'
        metadata.write_bytes(b'metadata')
        self.env['AYELOG_HOME'] = str(destination)
        self.cli(log.APP / 'log.py', 'init')
        self.assertTrue((destination / 'AyeLog.html').is_file())
        self.assertEqual(metadata.read_bytes(), b'metadata')

    def test_portable(self):
        archive = self.root / 'release.zip'
        package_app.package(archive)
        with ZipFile(archive) as release:
            self.assertEqual(len(release.namelist()), len(package_app.FILES))
            self.assertFalse(any('workstreams.md' in name for name in release.namelist()))
            release.extractall(self.root)
        app = self.root / 'AyeLog'
        self.cli(app / 'log.py', 'init')
        paths = json.loads(self.cli(app / 'log.py', 'paths').stdout)
        self.assertEqual(Path(paths['log']), self.data)
        self.env['AYELOG_HOME'] = str(app / 'private')
        self.assertNotEqual(self.cli(app / 'log.py', 'init', check=False).returncode, 0)
        self.env['AYELOG_HOME'] = 'relative'
        self.assertNotEqual(self.cli(app / 'log.py', 'init', check=False).returncode, 0)
        install.install(self.root / 'skills')
        self.assertIn(str(self.data), (self.root / 'skills/ayelog/SKILL.md').read_text(encoding='utf-8'))

    def test_editor_http(self):
        self.entry()
        with editor.ThreadingHTTPServer(('127.0.0.1', 0), editor.EditorHandler) as server:
            server.token = 'test-token'
            origin = 'http://127.0.0.1:' + str(server.server_port)
            with patch.object(log, 'EDITOR_ORIGIN', origin):
                worker = threading.Thread(target=server.serve_forever, daemon=True)
                worker.start()
                try:
                    def request(method, path, body=None, headers=None):
                        with contextlib.closing(http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)) as client:
                            client.request(method, path, body, headers or {})
                            response = client.getresponse()
                            return response.status, response.read()
                    self.assertIn(b'data-editor-token="test-token"', request('GET', '/AyeLog.html')[1])
                    self.assertEqual(request('GET', '/../log.py')[0], 404)
                    route = '/api/entries/tea-tasting'
                    draft = json.loads(request('GET', route)[1])
                    draft['summary'] = 'Edited over HTTP'
                    body = json.dumps(draft)
                    headers = {'Content-Type': 'application/json', 'Origin': origin, 'X-Log-Editor': server.token}
                    self.assertEqual(request('POST', route)[0], 403)
                    self.assertEqual(request('POST', route, body, headers)[0], 200)
                    self.assertEqual(request('POST', route, body, headers)[0], 409)
                    self.assertEqual(log.read_entry(self.item)['summary'], draft['summary'])
                finally:
                    server.shutdown()
                    worker.join()

