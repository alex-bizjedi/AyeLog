"""Edit canonical AyeLog entries from a browser on this computer."""

import argparse
import hashlib
import json
import mimetypes
import re
import secrets
import webbrowser
from datetime import datetime, timezone
from html.parser import HTMLParser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit
from urllib.request import ProxyHandler, build_opener

import log


ENTRY_ROUTE = re.compile(r'/api/entries/([a-z0-9]+(?:-[a-z0-9]+)*)')
MAX_EDIT_BYTES = 500_000


def canonical_entry(key):
    paths = [folder / f'{key}.md' for folder in log.entry_directories()]
    matches = [path for path in paths if path.is_file() and path.resolve().parent == path.parent.resolve()]
    if len(matches) != 1:
        raise FileNotFoundError(key)
    return matches[0]


def entry_for_edit(path):
    return log.entry_edit_data(log.read_entry(path))


def edited_entry(path, event, request, timestamp):
    if not isinstance(request, dict) or any(not isinstance(request.get(field), str) for field in log.EDIT_FIELDS):
        raise ValueError('Enter a headline, journal entry and optional evidence notes.')
    edits = {field: request[field].replace('\r\n', '\n').strip() for field in log.EDIT_FIELDS}
    if not edits['title'] or '\n' in edits['title'] or not edits['summary']:
        raise ValueError('Enter a one-line headline and a journal entry.')
    brief = event['folder'] in log.BRIEF_FOLDERS
    fields = ('date',) if event['overview'] else () if brief else log.TIMELINE_FIELDS
    timing = request.get('timing', {})
    if not isinstance(timing, dict) or any(field not in fields or not isinstance(value, str) or '\n' in value or '\r' in value
                                          for field, value in timing.items()):
        raise ValueError('Enter valid timeline fields for this item.')
    values = {field: timing.get(field, event.get(field, '')).strip() for field in fields}
    if 'workstream' in values:
        values['workstream'] = log.workstream_uid(values['workstream'])
    if all(event[field] == edits[field] for field in log.EDIT_FIELDS) and all(event.get(field, '') == value for field, value in values.items()):
        return event

    metadata = dict(line.split(':', 1) for line in event['header'].splitlines())
    metadata = {field: value.strip() for field, value in metadata.items()}
    metadata.update(values, human_edited=timestamp)
    header = '\n'.join(f'{field}: {value}' for field, value in metadata.items() if value)
    updated = f"---\n{header}\n---\n\n# {edits['title']}\n\n{edits['summary']}\n"
    if not brief:
        updated += f"\n## Evidence\n\n{edits['evidence']}\n\n### Sources\n\n{event['source_text'].rstrip()}\n"
    candidate = log.read_entry(path, updated.encode('utf-8'))
    if any(candidate[field] != edits[field] for field in log.EDIT_FIELDS) or candidate['sources'] != event['sources']:
        raise ValueError('Keep the Evidence and Sources section headings outside the editable text.')
    previous = {'saved_at': timestamp, 'markdown': event['current']}
    return log.read_entry(path, log.with_entry_versions(updated, [*event['history'], previous]))


def save_entry(path, request):
    if not isinstance(request, dict):
        raise ValueError('Expected an entry edit.')
    with log.write_lock():
        event = log.read_entry(path)
        if hashlib.sha256(event['raw']).hexdigest() != request.get('revision'):
            raise FileExistsError('This entry changed after you opened it. Copy your edits before reloading the entry.')
        timestamp = datetime.now(timezone.utc).isoformat(timespec='seconds')
        candidate = edited_entry(path, event, request, timestamp)
        log.validate_allocations(log.workstream_catalog(), [candidate])
        if candidate is event:
            return {'saved': False}
        if path.read_bytes() != event['raw']:
            raise FileExistsError('This entry changed while saving. Copy your edits before reloading the entry.')
        log.write_if_changed(path, candidate['raw'])
        # Latest text and history are committed together before publishing the HTML log.
        try:
            log.build_html()
        except (OSError, ValueError) as error:
            print(f'Entry saved but publication failed: {error}', flush=True)
            return {'saved': True, 'warning': 'Entry saved to Markdown. The HTML log could not refresh. Try reopening the editor.'}
    return {'saved': True}


def save_workstreams(request):
    if not isinstance(request, dict):
        raise ValueError('Expected workstream changes.')
    content = log.workstreams_markdown(request.get('items'))
    with log.write_lock():
        current = log.workstream_catalog()
        if current['revision'] != request.get('revision'):
            raise FileExistsError('The workstream directory changed. Close it and reopen to load the latest version.')
        snapshot = log.workstream_catalog(content)
        removed = log.read_json(log.CONFIG).keys() - {row['uid'] for row in snapshot['items']}
        if removed:
            raise ValueError(f'Clear local scope first with python log.py scope {sorted(removed)[0]}')
        log.validate_allocations(snapshot, (log.read_entry(path) for path in log.ENTRIES.glob('*.md')))
        if log.workstream_catalog()['revision'] != current['revision']:
            raise FileExistsError('The workstream directory changed while saving. Reopen it before retrying.')
        saved = log.write_if_changed(log.DATA / 'workstreams.md', content)
        if saved:
            try:
                log.build_html()
            except (OSError, ValueError) as error:
                print(f'Workstreams saved but publication failed: {error}', flush=True)
                return {**snapshot, 'warning': 'Workstreams saved to Markdown. Rebuild the log to refresh the published HTML.'}
        return snapshot


class OfflineEdits(HTMLParser):
    def __init__(self):
        super().__init__()
        self.collecting = False
        self.edits = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == 'script' and attributes.get('id') == 'offline-edits' and attributes.get('type') == 'application/json':
            if self.edits is not None:
                raise ValueError('The edited copy has more than one edit payload.')
            self.collecting = True

    def handle_data(self, data):
        if self.collecting:
            self.edits = json.loads(data)

    def handle_endtag(self, tag):
        if tag == 'script':
            self.collecting = False


def import_edits(export):
    if export.stat().st_size > 10_000_000:
        raise ValueError('Expected an edited AyeLog copy smaller than 10 MB.')
    parser = OfflineEdits()
    parser.feed(export.read_text(encoding='utf-8-sig'))
    parser.close()
    payload = parser.edits
    if not isinstance(payload, dict) or payload.get('version') != 1 or not isinstance(payload.get('entries'), dict):
        raise ValueError('Expected a AyeLog file created with Save edited copy.')

    with log.write_lock():
        changes = []
        conflicts = []
        for key, change in payload['entries'].items():
            if (not ENTRY_ROUTE.fullmatch('/api/entries/' + key) or not isinstance(change, dict)
                    or not isinstance(change.get('versions'), list) or not change['versions']):
                raise ValueError(f'Invalid edit record for {key}.')
            try:
                path = canonical_entry(key)
            except FileNotFoundError:
                conflicts.append(key)
                continue
            current = log.read_entry(path)
            candidates = [current['raw'], current['current'].encode('utf-8'),
                          *(row['markdown'].encode('utf-8') for row in current['history'])]
            base = next((raw for raw in candidates if hashlib.sha256(raw).hexdigest() == change.get('revision')), None)
            if base is None:
                conflicts.append(key)
                continue
            versions = [log.read_entry(path, base)]
            for version in change['versions']:
                stamp = version.get('saved_at') if isinstance(version, dict) else None
                if not isinstance(stamp, str) or datetime.fromisoformat(stamp).utcoffset() is None:
                    raise ValueError(f'Invalid edit time for {key}.')
                versions.append(edited_entry(path, versions[-1], version, stamp))
            applied = [index for index, version in enumerate(versions) if version['current'] == current['current']]
            if not applied:
                conflicts.append(key)
            elif applied[-1] < len(versions) - 1:
                candidate = current
                for version in change['versions'][applied[-1]:]:
                    candidate = edited_entry(path, candidate, version, version['saved_at'])
                log.check_candidate(path, candidate)
                changes.append((path, current, candidate))
        if conflicts:
            raise ValueError('Review the offline edits alongside the newer or missing workspace entries before importing: '
                             + ', '.join(conflicts))
        for path, current, candidate in changes:
            if path.read_bytes() != current['raw']:
                raise FileExistsError(f'{path.name} changed during import. Rerun the import.')
            log.write_if_changed(path, candidate['raw'])
        log.build_html()
    print(f'Imported offline edits to {len(changes)} entries.')


def replace_entry(key, source, revision):
    if not ENTRY_ROUTE.fullmatch('/api/entries/' + key):
        raise ValueError('Use a valid entry ID.')
    path = canonical_entry(key)
    with log.write_lock():
        current = log.read_entry(path)
        if hashlib.sha256(current['raw']).hexdigest() != revision:
            raise FileExistsError('Item changed since reading. Reconcile against a fresh copy first.')
        replacement = log.read_entry(path, source.read_bytes())
        if current.get('human_edited') != replacement.get('human_edited'):
            raise ValueError('Keep the original human_edited field when updating an entry through this command.')
        log.check_candidate(path, replacement)
        if path.read_bytes() != current['raw']:
            raise FileExistsError('Item changed during replacement.')
        if current['current'] == replacement['current']:
            return
        previous = {'saved_at': datetime.now(timezone.utc).isoformat(), 'markdown': current['current']}
        log.write_if_changed(path, log.with_entry_versions(replacement['current'], [*current['history'], previous]))
        log.build_html()


def linked_files():
    files = {log.DATA / 'AyeLog.md', log.DATA / 'workstreams.md'}
    for path in log.entry_files():
        files.add(path)
        for source in log.read_entry(path)['sources']:
            url = urlsplit(source['url'] or '')
            if url.path and not url.scheme:
                files.add((log.OUTPUT / unquote(url.path)).resolve())
    return files


def create_item(request):
    if not isinstance(request, dict) or not all(isinstance(v, str) for v in request.values()):
        raise ValueError('Expected a new item.')
    mode = request.get('mode')
    title = request.get('headline', '').strip()
    body = request.get('body', '').strip()
    if not title or len(title.splitlines()) != 1 or not body or re.search(r'(?m)^#{2,3} (Evidence|Sources|Version history)', body):
        raise ValueError('Use one headline and a journal note without reserved headings.')
    now = datetime.now().astimezone()
    header = f'human_edited: {now.isoformat(timespec="seconds")}\n'
    key = request.get('key', '')
    if not re.fullmatch('[a-f0-9]{24}', key):
        raise ValueError('Reopen the form to create a new item.')
    key = (re.sub('[^a-z0-9]+', '-', title.lower())[:45].strip('-') or 'item') + '-' + key[:10]
    if mode in ('overview', 'choice'):
        folder = 'decisions-ahead' if mode == 'choice' else 'current-position'
        header += 'order: 10'
        if mode == 'overview':
            key = 'position-summary'
            header += f'\ndate: {now.date()}'
    elif mode in ('plan', 'entry'):
        folder = 'entries'
        kind = request.get('category')
        if kind not in log.KINDS or any(len(request.get(k, '').splitlines()) != 1 for k in ('stream', 'timing', 'source')):
            raise ValueError('Complete the date, workstream and source.')
        header += ('when' if mode == 'plan' else 'date') + ': ' + request['timing'].strip()
        header += f'\nkind: {kind}\nworkstream: {request["stream"]}'
        body += f'\n\n## Evidence\n\n### Sources\n\n- **Owner** Personal note\n  {request["source"].strip()}'
    else:
        raise ValueError('Choose an item type.')
    content = f'---\n{header}\n---\n\n# {title}\n\n{body}\n'.encode()
    log.append_item(folder, key, content)
    return {'id': key}


class EditorHandler(BaseHTTPRequestHandler):
    def reply(self, status, data, content_type='application/json; charset=utf-8'):
        if isinstance(data, dict):
            data = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('X-AyeLog', hashlib.sha256(str(log.DATA).encode()).hexdigest())
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Frame-Options', 'DENY')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get('Host') != urlsplit(log.EDITOR_ORIGIN).netloc:
            return self.reply(HTTPStatus.FORBIDDEN, {'error': 'Use the local editor address.'})
        route = unquote(urlsplit(self.path).path)
        if route == '/':
            self.send_response(HTTPStatus.SEE_OTHER)
            self.send_header('Location', log.EDITOR_URL)
            self.end_headers()
            return
        try:
            if route == '/api/workstreams':
                return self.reply(HTTPStatus.OK, log.workstream_catalog())
            entry_match = ENTRY_ROUTE.fullmatch(route)
            if entry_match:
                return self.reply(HTTPStatus.OK, entry_for_edit(canonical_entry(entry_match[1])))
            path = (log.ROOT / route.lstrip('/')).resolve()
            if path == log.OUTPUT / log.HTML_NAME:
                page = path.read_text(encoding='utf-8').replace('<body>', f'<body data-editor-token="{self.server.token}">', 1)
                return self.reply(HTTPStatus.OK, page.encode('utf-8'), 'text/html; charset=utf-8')
            if path.is_relative_to(log.ROOT) and path in linked_files():
                content_type = mimetypes.guess_type(path)[0] if path.suffix.casefold() == '.pdf' else 'text/plain; charset=utf-8'
                return self.reply(HTTPStatus.OK, path.read_bytes(), content_type or 'application/octet-stream')
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            return self.reply(HTTPStatus.INTERNAL_SERVER_ERROR, {'error': 'Could not read the current log. Check the editor console.'})
        self.reply(HTTPStatus.NOT_FOUND, {'error': 'Entry or source file not found.'})

    def do_POST(self):
        route = urlsplit(self.path).path
        entry_match = ENTRY_ROUTE.fullmatch(route)
        if not entry_match and route not in ('/api/workstreams', '/api/create'):
            return self.reply(HTTPStatus.NOT_FOUND, {'error': 'Entry not found.'})
        if (self.headers.get('Host') != urlsplit(log.EDITOR_ORIGIN).netloc
                or self.headers.get('Origin') != log.EDITOR_ORIGIN
                or not secrets.compare_digest(self.headers.get('X-Log-Editor', ''), self.server.token)):
            return self.reply(HTTPStatus.FORBIDDEN, {'error': 'Reopen the local editor to save.'})
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if self.headers.get_content_type() != 'application/json' or not 0 < size <= MAX_EDIT_BYTES:
                raise ValueError('The editor requires a JSON edit under 500 KB.')
            request = json.loads(self.rfile.read(size))
            response = (create_item(request) if route == '/api/create' else save_workstreams(request) if route == '/api/workstreams'
                        else save_entry(canonical_entry(entry_match[1]), request))
        except FileExistsError as error:
            return self.reply(HTTPStatus.CONFLICT, {'error': str(error)})
        except FileNotFoundError:
            return self.reply(HTTPStatus.NOT_FOUND, {'error': 'This entry no longer exists.'})
        except ValueError as error:
            return self.reply(HTTPStatus.BAD_REQUEST, {'error': str(error)})
        except OSError as error:
            print(f'Editor save failed: {error}', flush=True)
            return self.reply(HTTPStatus.INTERNAL_SERVER_ERROR, {'error': 'Could not write the entry. Your draft is still open.'})
        self.reply(HTTPStatus.OK, response)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--no-browser', action='store_true', help='Start the workspace editor without opening a browser.')
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument('--import-edits', type=Path, help='Recover edits from an older portable copy.')
    actions.add_argument('--replace-entry', nargs=2, metavar=('ENTRY_ID', 'MARKDOWN_FILE'),
                         help='Apply a reviewed Markdown update and preserve the previous version.')
    parser.add_argument('--revision', help='Original SHA-256 printed by log.py read ID')
    args = parser.parse_args()
    if args.replace_entry and not args.revision:
        parser.error('--replace-entry requires --revision from log.py read ID')
    log.check_location()
    if args.import_edits or args.replace_entry:
        log.check_log()
    if args.import_edits:
        import_edits(args.import_edits)
        return
    if args.replace_entry:
        key, source = args.replace_entry
        replace_entry(key, Path(source), args.revision)
        return
    log.initialize()
    log.build()
    address = urlsplit(log.EDITOR_ORIGIN)
    try:
        server = ThreadingHTTPServer((address.hostname, address.port), EditorHandler)
    except OSError as bind_error:
        try:
            with build_opener(ProxyHandler({})).open(log.EDITOR_URL, timeout=1) as response:
                if response.headers.get('X-AyeLog') != hashlib.sha256(str(log.DATA).encode()).hexdigest():
                    raise bind_error
        except OSError:
            raise bind_error from None
        print(f'AyeLog editor is already available at {log.EDITOR_URL}', flush=True)
        if not args.no_browser:
            webbrowser.open(log.EDITOR_URL)
        return
    with server:
        server.token = secrets.token_urlsafe(32)
        print(f'AyeLog editor available at {log.EDITOR_URL}\nPress Ctrl+C to stop.', flush=True)
        if not args.no_browser:
            webbrowser.open(log.EDITOR_URL)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    log.run(main)
