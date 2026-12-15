"""Build the AyeLog HTML log and inventory scoped source changes."""

import argparse
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from calendar import monthrange
from contextlib import contextmanager
from datetime import date, datetime
from html import escape
from pathlib import Path
from string import Template
from urllib.parse import quote, unquote, urlsplit


APP = Path(__file__).resolve().parent


def private_path(variable, default):
    path = Path(os.environ.get(variable) or Path.home() / default).expanduser()
    if not path.is_absolute():
        raise ValueError(f'Use an absolute path for {variable}.')
    return path.resolve()


PROJECT_MARKER = '.ayelog-project'
PROJECT_VERSION = 'AyeLog project v1\n'
project_marker = APP.parent / PROJECT_MARKER
installed = (APP.name == 'app' and project_marker.is_file()
             and project_marker.read_text(encoding='utf-8') == PROJECT_VERSION)
DATA = private_path('AYELOG_HOME', APP.parent / 'Journal' if installed else 'AyeLog-data')
ROOT = OUTPUT = DATA
ENTRIES = DATA / 'entries'
state_root = private_path('AYELOG_STATE', '.ayelog')
WORK = state_root / hashlib.sha256(os.fsencode(os.path.normcase(DATA))).hexdigest()[:20]
STATE = WORK / 'checkpoint.json'
PENDING = WORK / 'pending'
CONFIG = WORK / 'scopes.json'
KINDS = ('Decision', 'Finding', 'Delivery', 'Proposal', 'Plan')
EDITOR_ORIGIN = 'http://127.0.0.1:8766'
HTML_NAME = "AyeLog.html"
EDITOR_URL = f'{EDITOR_ORIGIN}/{HTML_NAME}'
EDIT_FIELDS = ('title', 'summary', 'evidence')
TIMELINE_FIELDS = ('date', 'when', 'recorded', 'kind', 'short_title', 'starred', 'workstream')
WORKSTREAM_FIELDS = ('name', 'description', 'owner')
UID_PATTERN = r'[a-z0-9]+(?:-[a-z0-9]+)*'
BRIEF_FOLDERS = ('current-position', 'decisions-ahead')
HISTORY_HEADER = '\n\n<!-- ayelog-versions -->\n## Version history\n\n'
HISTORY_VERSION = re.compile(r'### Superseded ([^\n]+)\n\n(`{3,})markdown\n(.*?)\n\2\n(?:\n|\Z)', re.DOTALL)


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}


def json_text(value):
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + '\n'


def workstream_uid(value):
    return value


def workstreams_markdown(items):
    if not isinstance(items, list):
        raise ValueError('Expected a list of workstreams.')
    names, uids = set(), set()
    blocks = ['# Workstreams']
    for item in items:
        if not isinstance(item, dict) or set(item) != {'uid', *WORKSTREAM_FIELDS} or any(
            not isinstance(value, str) or '\n' in value or '\r' in value for value in item.values()
        ):
            raise ValueError('Use one line each for the workstream name, description and owner.')
        uid = item['uid']
        name = item['name'].strip().casefold()
        if not re.fullmatch(UID_PATTERN, uid) or uid in uids:
            raise ValueError('Each workstream must have a unique lowercase UID.')
        if not name or name in names:
            raise ValueError('Give every workstream a unique name.')
        uids.add(uid)
        names.add(name)
        blocks.append('\n'.join([f'## {uid}', *(f'- {field.capitalize()}: {item[field].strip()}'.rstrip()
                                                  for field in WORKSTREAM_FIELDS)]))
    return '\n\n'.join(blocks) + '\n'


def workstream_catalog(raw=None):
    if raw is None:
        raw = (DATA / 'workstreams.md').read_bytes().decode('utf-8')
    heading, *blocks = re.split(r'^## ', raw.removeprefix('\ufeff').replace('\r\n', '\n'), flags=re.M)
    if heading.strip() != '# Workstreams':
        raise ValueError('Expected the Workstreams heading in workstreams.md.')
    items = []
    for block in blocks:
        match = re.fullmatch(r'([^\n]+)\n- Name:([^\n]*)\n- Description:([^\n]*)\n- Owner:([^\n]*)\s*', block)
        if not match:
            raise ValueError('Each workstream in workstreams.md needs a UID, Name, Description and Owner.')
        items.append(dict(zip(('uid', *WORKSTREAM_FIELDS), (value.strip() for value in match.groups()), strict=True)))
    workstreams_markdown(items)
    return {'items': items, 'raw': raw, 'revision': hashlib.sha256(raw.encode('utf-8')).hexdigest(),
            'aliases': {}}


def validate_allocations(catalog, events):
    known = {item['uid'] for item in catalog['items']}
    for event in events:
        if event['folder'] == 'entries' and event['workstream'] not in known:
            raise ValueError(f'Workstream {event["workstream"]} is assigned to {event["id"]}. Reassign the entry before removing it.')


def write_if_changed(path, content):
    data = content.encode('utf-8') if isinstance(content, str) else content
    if path.exists() and path.read_bytes() == data:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        handle.write(data)
    temporary = Path(handle.name)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return True


def day_label(value):
    day = date.fromisoformat(value)
    return f'{day.day} {day:%b %Y}'


def reference_timing(value):
    horizon = value.casefold()
    if horizon in ('soon', 'later'):
        return (0 if horizon == 'soon' else 2, '', ''), horizon.capitalize()
    quarter = re.fullmatch(r'([0-9]{4})-Q([1-4])', value)
    if quarter:
        year, number = map(int, quarter.groups())
        first_month = 3 * number - 2
        last_month = first_month + 2
        start = date(year, first_month, 1)
        end = date(year, last_month, monthrange(year, last_month)[1])
        return (1, start.isoformat(), end.isoformat()), f'Q{number} {year}'
    if re.fullmatch(r'[0-9]{4}-[0-9]{2}', value):
        month_start = date.fromisoformat(f'{value}-01')
        last_day = monthrange(month_start.year, month_start.month)[1]
        month_end = month_start.replace(day=last_day).isoformat()
        return (1, month_end, month_end), month_start.strftime('%B %Y')
    start, separator, end = value.partition('/')
    if re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', start):
        start_label = day_label(start)
        if not separator:
            return (1, start, ''), start_label
        if re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', end) and end >= start:
            end_label = day_label(end)
            if start[:7] == end[:7]:
                return (1, start, end), f'{date.fromisoformat(start).day}–{end_label}'
            return (1, start, end), f'{start_label} – {end_label}'
    raise ValueError('Expected YYYY-MM-DD, YYYY-MM, YYYY-Q1 through YYYY-Q4, a date range, Soon or Later')


def workspace_url(path):
    path = path.resolve()
    if not path.is_relative_to(ROOT):
        raise ValueError(f'Link outside workspace: {path}')
    return quote(Path(os.path.relpath(path, OUTPUT)).as_posix(), safe='/')


def source_url(target, entry):
    parsed = urlsplit(target)
    if parsed.scheme in ('https', 'http') and parsed.hostname:
        return target
    if parsed.scheme or parsed.netloc or not parsed.path or parsed.path.startswith('/') or parsed.query:
        raise ValueError(f'Expected a relative workspace link or web URL in {entry.name}: {target}')
    url = workspace_url(entry.parent / unquote(parsed.path))
    return url + (f'#{quote(unquote(parsed.fragment))}' if parsed.fragment else '')


def read_sources(text, entry):
    sources = []
    for row in re.split(r'(?m)(?=^- )', text.strip()):
        if not row:
            continue
        match = re.fullmatch(r'- \*\*(.+?)\*\* (.+)\n((?: {2}\S.*\n?)+)', row.rstrip())
        if not match:
            raise ValueError(f'Expected a source bullet and indented locator in {entry.name}')
        source_type, label, locator = match.groups()
        link = re.fullmatch(r'\[([^\]]+)\]\((?:<([^>]+)>|([^\s]+))\)', label)
        url = None
        if link:
            label, angle_target, bare_target = link.groups()
            url = source_url(angle_target or bare_target, entry)
        sources.append({'type': source_type, 'label': label, 'url': url,
                        'locator': ' '.join(line.strip() for line in locator.splitlines())})
    return sources


ENTRY_SECTIONS = re.compile(
    r'---\n(.+?)\n---\n\s*# ([^\n]+)\n(.+?)\n## Evidence\n(.*?)\n### Sources\n(.+)\s*',
    re.DOTALL,
)
BRIEF_SECTIONS = re.compile(r'---\n(.+?)\n---\n\s*# ([^\n]+)\n(.+)\s*', re.DOTALL)


def entry_directories():
    return (ENTRIES, *(DATA / folder for folder in BRIEF_FOLDERS))


def entry_files():
    return [path for folder in entry_directories() for path in sorted(folder.iterdir()) if path.suffix.lower() == '.md']


def split_entry_versions(raw):
    raw = raw.replace('\r\n', '\n').replace('\r', '\n')
    current, separator, previous = raw.partition(HISTORY_HEADER)
    history = []
    offset = 0
    while separator and offset < len(previous):
        version = HISTORY_VERSION.match(previous, offset)
        if not version:
            raise ValueError('Invalid Version history in the entry Markdown.')
        stamp, _, markdown = version.groups()
        if datetime.fromisoformat(stamp).utcoffset() is None:
            raise ValueError('A version timestamp must include a time zone.')
        history.append({'saved_at': stamp, 'markdown': markdown})
        offset = version.end()
    if separator and not history:
        raise ValueError('Version history needs at least one earlier entry.')
    return current, history


def with_entry_versions(current, history):
    if not history:
        return current.encode('utf-8')
    blocks = []
    for version in history:
        markdown = version['markdown']
        longest = max((len(run) for run in re.findall(r'`+', markdown)), default=0)
        fence = '`' * max(3, longest + 1)
        blocks.append(f"### Superseded {version['saved_at']}\n\n{fence}markdown\n{markdown}\n{fence}\n")
    return (current + HISTORY_HEADER + '\n'.join(blocks)).encode('utf-8')


def read_entry(entry, raw=None, *, example=False):
    entry_url = '#' if example else workspace_url(entry)
    raw = entry.read_bytes() if raw is None else raw
    current, history = split_entry_versions(raw.decode('utf-8'))
    text = current.removeprefix('\ufeff').replace('\r\n', '\n').replace('\r', '\n')
    folder = entry.parent.name
    brief = folder in BRIEF_FOLDERS
    sections = (BRIEF_SECTIONS if brief else ENTRY_SECTIONS).fullmatch(text)
    if not sections:
        raise ValueError(f'Invalid Markdown entry structure in {entry.name}')
    header, title, summary = sections.groups()[:3]
    evidence, sources = ('', '') if brief else sections.groups()[3:]
    allowed = {'human_edited', 'order', 'related', 'date'} if brief else {
        'human_edited', 'date', 'recorded', 'when', 'kind', 'workstream', 'short_title', 'starred',
    }
    metadata = {}
    for line in header.splitlines():
        name, separator, value = line.partition(':')
        if not separator or name not in allowed or name in metadata or not value.strip():
            raise ValueError(f'Invalid front matter in {entry.name}: {line}')
        metadata[name] = value.strip()
    if not title.strip() or not summary.strip():
        raise ValueError(f'Missing title or text in {entry.name}')
    if 'short_title' in metadata and not (1 <= len(metadata['short_title'].split()) <= 4):
        raise ValueError(f'Use up to four words for short_title in {entry.name}')
    if 'starred' in metadata and metadata['starred'] not in ('true', 'false'):
        raise ValueError(f'Use true or false for starred in {entry.name}')
    if 'human_edited' in metadata and datetime.fromisoformat(metadata['human_edited']).utcoffset() is None:
        raise ValueError(f'Human edit time must include a time zone in {entry.name}')
    overview = folder == 'current-position' and entry.stem == 'position-summary'
    if brief:
        if not re.fullmatch(r'[0-9]+', metadata.get('order', '')) or ('date' in metadata) != overview:
            raise ValueError(f'Use a numeric order and put the brief date in position-summary.md in {entry.name}')
        metadata['order'] = int(metadata['order'])
        metadata['related'] = [key.strip() for key in metadata['related'].split(',')] if 'related' in metadata else []
    elif metadata.get('kind') not in KINDS or 'workstream' not in metadata or ('date' in metadata) == ('when' in metadata):
        raise ValueError(f'Use one date or when field, a known kind, and a workstream in {entry.name}')
    if not brief:
        metadata['workstream'] = workstream_uid(metadata['workstream'])
        if not re.fullmatch(UID_PATTERN, metadata['workstream']):
            raise ValueError(f'Use a workstream UID in {entry.name}')
    if overview:
        if date.fromisoformat(metadata['date']).isoformat() != metadata['date']:
            raise ValueError(f'Use YYYY-MM-DD in {entry.name}')
    if not brief:
        if 'when' in metadata and (metadata['kind'] not in ('Plan', 'Proposal') or 'recorded' in metadata):
            raise ValueError(f'Use when with Plan or Proposal and omit recorded in {entry.name}')
        reference = metadata.get('date') or metadata['when']
        try:
            sort_key, label = reference_timing(reference)
        except ValueError as error:
            raise ValueError(f'Invalid reference time in {entry.name}: {reference}. {error}') from error
        if 'date' in metadata and sort_key[0] != 1:
            raise ValueError('Use Soon or Later only for upcoming activities.')
        metadata['sort_key'] = sort_key
        metadata['timing_label'] = label
        if 'recorded' in metadata:
            recorded = date.fromisoformat(metadata['recorded'])
            month_start = reference + '-01' if len(reference) == 7 and '-Q' not in reference else ''
            first_day = month_start or sort_key[1]
            if recorded.isoformat() != metadata['recorded'] or (first_day and metadata['recorded'] < first_day):
                raise ValueError(f'Use a recorded date on or after the start of the reference period in {entry.name}')
    source_rows = [] if brief else read_sources(sources, entry)
    if not brief and not source_rows:
        raise ValueError(f'Add at least one source in {entry.name}')
    return {**metadata, 'id': entry.stem, 'folder': folder, 'overview': overview, 'title': title.strip(),
            'summary': summary.strip(), 'evidence': evidence.strip(), 'sources': source_rows, 'entry_url': entry_url,
            'source_text': sources, 'header': header, 'raw': raw, 'current': current, 'history': history}


EMPHASIS = re.compile(r'(\*\*|==)(\S(?:[^\n]*?\S)?)\1')


def html_inline(markdown, depth=0):
    if depth >= 8:
        return escape(markdown)
    parts = []
    end = 0
    for match in EMPHASIS.finditer(markdown):
        parts.append(escape(markdown[end:match.start()]))
        tag = 'strong' if match[1] == '**' else 'mark'
        parts.append(f'<{tag}>{html_inline(match[2], depth + 1)}</{tag}>')
        end = match.end()
    parts.append(escape(markdown[end:]))
    return ''.join(parts)


def html_paragraphs(markdown):
    blocks = []
    for paragraph in re.split(r'\n\s*\n', markdown.strip()):
        if not paragraph:
            continue
        lines = paragraph.splitlines()
        if all(line.startswith('> ') for line in lines):
            blocks.append(f'<blockquote><p>{html_inline(" ".join(line[2:] for line in lines))}</p></blockquote>')
        else:
            blocks.append(f'<p>{html_inline(" ".join(lines))}</p>')
    return ''.join(blocks)


def entry_edit_data(event):
    return {**{field: event[field] for field in EDIT_FIELDS}, 'revision': hashlib.sha256(event['raw']).hexdigest(),
            **{field: event.get(field, '') for field in TIMELINE_FIELDS},
            'folder': event['folder'], 'overview': event['overview'],
            'history': event['history'], 'markdown': event['current'], 'raw': event['raw'].decode('utf-8'),
            'saved_at': event.get('human_edited')}


def validate(timeline, brief):
    timeline_ids = {event['id'] for event in timeline}
    ids = set()
    for template in ('timeline.html', 'compose.html', 'welcome.html'):
        ids.update(re.findall(r' id="([a-z0-9-]+)"', (APP / template).read_text(encoding='utf-8')))
    for event in timeline + brief:
        key = event['id']
        if key in ids or key.startswith('workstream-') or not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', key):
            raise ValueError(f'Invalid, reserved or duplicate event ID: {key}')
        ids.add(key)
        for source in event['sources']:
            if not all(source[field].strip() for field in ('type', 'label', 'locator')):
                raise ValueError(f'Incomplete source for {key}')
        if set(event.get('related', [])) - timeline_ids:
            raise ValueError(f'Check the timeline references for {key}')


def html_source(source):
    url = source['url']
    label = escape(source['label'])
    if url:
        label = f'<a href="{escape(url)}">{label}</a>'
    return (f'<span class="source-type">{escape(source["type"])}</span> '
            f'{label}<span class="locator">{escape(source["locator"])}</span>')


def reference_link(key, event):
    return f'<a href="#{key}">{html_inline(event["title"])}</a>'


def entry_revision_controls(entry):
    versions = ''.join(
        f'<details class="version"><summary>{index} · Superseded '
        f'<time datetime="{escape(version["saved_at"])}">{escape(version["saved_at"])}</time></summary>'
        f'<pre>{escape(version["markdown"])}</pre></details>'
        for index, version in reversed(list(enumerate(entry['history'], start=1)))
    )
    edited = f' title="{escape(entry["human_edited"])}"' if 'human_edited' in entry else ' hidden'
    hidden = '' if versions else ' hidden'
    return (f'<p class="human-edited"{edited}>Human edited</p>'
            f'<details class="entry-versions"{hidden}><summary aria-describedby="{entry["id"]}--title">Version history</summary>'
            f'<div class="version-list">{versions}</div></details>')


def edit_link(key):
    return (f'<a class="edit-entry" href="#edit:{key}" id="{key}--edit" '
            f'aria-labelledby="{key}--edit {key}--title">Edit</a>')


def render_brief(entry, timeline, embedded=False):
    key = entry['id']
    title = html_inline(entry['title'])
    title_id = f'{key}--title'
    refs = ''.join(reference_link(related, timeline[related]) for related in entry['related'])
    body = f'<div class="brief-copy">{html_paragraphs(entry["summary"])}</div>'
    if refs:
        body += (f'<details class="trail"><summary aria-describedby="{title_id}">Related entries ({len(entry["related"])})</summary>'
                 f'{refs}</details>')
    tools = (f'<div class="item-tools">{entry_revision_controls(entry)}<p class="entry-file">'
             f'<a href="{escape(entry["entry_url"])}" aria-describedby="{title_id}">Open Markdown item</a></p></div>')
    if entry['overview']:
        content = (f'<div class="entry-heading"><h3 id="{title_id}" class="entry-title">{title}</h3>{edit_link(key)}</div>'
                   f'<details id="brief-more"><summary>Read full brief</summary>{body}{tools}</details>')
    elif entry['folder'] == 'decisions-ahead':
        content = (f'<details class="decision-body"><summary><h3 id="{title_id}" class="entry-title">{title}</h3></summary>'
                   f'<div class="decision-note">{body}{tools}{edit_link(key)}</div></details>')
    elif embedded:
        content = (f'<div class="entry-heading"><h4 id="{title_id}" class="entry-title">{title}</h4>{edit_link(key)}</div>'
                   f'{body}{tools}')
    else:
        icon = 'journal-icon'
        content = (f'<details class="stream"><summary><svg aria-hidden="true"><use href="#{icon}"/></svg>'
                   f'<span id="{title_id}" class="entry-title">{title}</span></summary>{body}{tools}</details>{edit_link(key)}')
    return f'<article class="log-item brief-item" id="{key}" tabindex="-1">{content}</article>'


def render_workstreams(catalog, timeline, brief, by_id):
    by_stream = {}
    for entry in timeline:
        by_stream.setdefault(entry['workstream'], []).append(entry)
    brief_by_stream = {}
    unlinked_brief = []
    for entry in sorted(brief, key=lambda item: item['order']):
        if entry['folder'] != 'current-position' or entry['overview']:
            continue
        uid = entry['id'].removeprefix('position-') if entry['id'].startswith('position-') else None
        if uid in {row["uid"] for row in catalog["items"]} and uid not in brief_by_stream:
            brief_by_stream[uid] = entry
        else:
            unlinked_brief.append(entry)

    ordered = sorted(
        enumerate(catalog['items']),
        key=lambda pair: (-len(by_stream.get(pair[1]['uid'], ())), pair[0]),
    )
    cards = []
    for _, item in ordered:
        uid = item['uid']
        entries = sorted(by_stream.get(uid, ()), key=lambda e: (e['sort_key'], e['id']), reverse=True)
        count = len(entries)
        count_label = f'{count} {"entry" if count == 1 else "entries"}'
        owner = item.get('owner', '').strip()
        meta = f'{count_label} · Owner: {owner}' if owner else count_label
        icon = 'journal-icon'
        desc = item.get('description', '').strip()
        parts = [f'<p class="workstream-desc">{html_inline(desc)}</p>' if desc else '']
        linked = brief_by_stream.get(uid)
        if linked:
            parts.append(f'<div class="workstream-brief">{render_brief(linked, by_id, embedded=True)}</div>')
        elif entries:
            links = ''.join(f'<li>{reference_link(e["id"], e)}</li>' for e in entries[:4])
            parts.append(f'<div class="workstream-recent"><p class="workstream-subhead">Recent entries</p><ul>{links}</ul></div>')
        else:
            parts.append('<p class="workstream-empty">No timeline entries logged yet.</p>')
        if count:
            parts.append(
                f'<div class="workstream-actions">'
                f'<button type="button" class="filter-workstream" data-filter-workstream="{escape(uid)}">'
                f'Filter timeline ({count}) →</button></div>'
            )
        cards.append(
            f'<article class="workstream-card" id="workstream-{escape(uid)}" data-workstream="{escape(uid)}" tabindex="-1">'
            f'<details class="stream"><summary><svg aria-hidden="true"><use href="#{icon}"/></svg>'
            f'<span class="workstream-heading"><span class="workstream-name">{html_inline(item["name"])}</span>'
            f'<span class="workstream-meta">{html_inline(meta)}</span></span></summary>'
            f'<div class="workstream-body">{"".join(parts)}</div></details></article>'
        )
    cards.extend(render_brief(entry, by_id) for entry in unlinked_brief)
    return ''.join(cards)


def render_entries(events, source_index, workstreams):
    html_entries = []
    for event in events:
        key, kind, workstream = event['id'], event['kind'], event['workstream']
        starred = event.get('starred') == 'true'
        pressed = 'true' if starred else 'false'
        star = '★' if starred else '☆'
        title, summary = event['title'], event['summary']
        if 'when' in event:
            timing_html = escape(event['timing_label'])
            sort_attribute = f' data-sort="{"|".join(map(str, event["sort_key"]))}" data-when="{escape(event["when"])}"'
            recorded = ''
        else:
            event_date = event['date']
            timing_html = escape(event['timing_label'])
            if re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', event_date):
                timing_html = f'<time datetime="{event_date}">{timing_html}</time>'
            sort_attribute = f' data-date="{escape(event_date)}"'
            recorded = f' · Recorded {day_label(event["recorded"])}' if event.get('recorded', event_date) != event_date else ''
        note = html_paragraphs(event['evidence'])
        sources = ''.join(f'<li>{html_source(source)}</li>' for source in event['sources'])
        for source in event['sources']:
            source_index.append(f'<li>{html_source(source)}<span class="locator">{reference_link(key + "--evidence", event)}</span></li>')
        html_entries.append(f'''<article class="log-item event" id="{key}" tabindex="-1" data-kind="{kind}" data-workstream="{escape(workstream)}"{sort_attribute}>
          <div class="event-date">{timing_html}</div>
          <div class="event-body"><div class="meta"><span class="kind {kind.lower()}">{kind}</span><span class="event-context"><span class="event-workstream">{escape(workstreams[workstream])}</span>{escape(recorded)}</span>
          <div class="entry-actions"><button class="star-toggle" type="button" aria-label="Star entry" aria-pressed="{pressed}" aria-describedby="{key}--title"><span aria-hidden="true">{star}</span></button>{edit_link(key)}</div></div>
          <details class="journal"><summary><h3 class="short-title">{escape(event.get('short_title', ''))}</h3><h3 id="{key}--title" class="entry-title">{html_inline(title)}</h3><span class="sr">Journal entry</span></summary>
          <div class="journal-body"><div class="journal-copy">{html_paragraphs(summary)}</div>
          </div></details><div class="item-tools">
          <details class="evidence" id="{key}--evidence" tabindex="-1"><summary aria-describedby="{key}--title">Evidence and sources</summary><div class="evidence-copy">{note}</div>
          <ul class="sources">{sources}</ul><p class="entry-file"><a href="{escape(event['entry_url'])}">Open Markdown entry</a></p>
          </details>{entry_revision_controls(event)}</div></div>
        </article>''')
    return ''.join(html_entries)


@contextmanager
def write_lock():
    WORK.mkdir(parents=True, exist_ok=True)
    with (WORK / 'build.lock').open('a+b') as handle:
        if os.name == 'nt':
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def build():
    with write_lock():
        build_html()


def inline_asset(name, mime):
    data = (APP / name).read_bytes()
    return f'data:{mime};base64,{base64.b64encode(data).decode("ascii")}'


INTERVIEWS = ('pending', 'started', 'deferred', 'completed', 'declined')
INTERVIEW_TEMPLATE = """# Owner interview

interview: pending

Read this before each owner conversation about the log. Offer the interview if pending or deferred.
Resume if started. Skip the offer if completed or declined. Never delay a requested entry.
See AyeLog.md for the interview and DRIVE.md for remote access.
"""


def interview_status(folder, new=None, expected=None):
    path = folder / 'onboarding.md'
    if linked(path):
        raise ValueError('Unexpected linked onboarding.md.')
    original = path.read_bytes() if path.exists() else None
    content = original.decode('utf-8') if original is not None else INTERVIEW_TEMPLATE
    matches = list(re.finditer(r'^interview:[ \t]*([^\r\n]*)', content, re.M))
    if len(matches) != 1 or matches[0][1].strip() not in INTERVIEWS:
        raise ValueError('Check onboarding.md for a single valid interview status.')
    status = matches[0][1].strip()
    if new is not None:
        if expected != status or new not in INTERVIEWS:
            raise ValueError(f'Check onboarding.md again. Expected --expect {status}.')
        start, end = matches[0].span(1)
        updated = (content[:start] + new + content[end:]).encode('utf-8')
        if original is None:
            with path.open('xb') as handle:
                handle.write(updated)
        else:
            if path.read_bytes() != original:
                raise ValueError('onboarding.md changed during the update.')
            write_if_changed(path, updated)
        if path.read_bytes() != updated:
            raise ValueError('Could not verify onboarding.md.')
        status = new
    return dict(status=status, offer=status in ('pending', 'deferred', 'started'))


def folder_instructions():
    skill = APP / 'skills' / 'ayelog'
    pointer = ('# AyeLog journal\n\nRead [AGENTS.md](AGENTS.md) and [AyeLog.md](AyeLog.md) '
               'in this folder before working on the log. Follow the owner’s local guidance. '
               'Keep Markdown and its version history intact.\n')
    return {'AyeLog.md': (skill / 'SKILL.md').read_text(encoding='utf-8'),
            'AGENTS.md': (skill / 'folder.md').read_text(encoding='utf-8'),
            'DRIVE.md': (skill / 'drive.md').read_text(encoding='utf-8'),
            'onboarding.md': INTERVIEW_TEMPLATE,
            'CLAUDE.md': pointer, 'GEMINI.md': pointer}


def render_page(records, catalog, *, demo=False, landing=False):
    timeline = [entry for entry in records if entry['folder'] not in BRIEF_FOLDERS]
    brief = [entry for entry in records if entry['folder'] in BRIEF_FOLDERS]
    validate(timeline, brief)
    validate_allocations(catalog, timeline)
    workstreams = {item['uid']: item['name'] for item in catalog['items']}
    events = sorted((entry for entry in timeline if 'date' in entry),
                    key=lambda item: item['sort_key'], reverse=True)
    upcoming = sorted((entry for entry in timeline if 'when' in entry),
                      key=lambda item: (item['sort_key'], item['title'].casefold()))
    by_id = {entry['id']: entry for entry in timeline}
    summary = next((entry for entry in brief if entry['overview']), None)
    decisions_panel = ''.join(
        render_brief(entry, by_id) for entry in sorted(brief, key=lambda item: item['order'])
        if entry['folder'] == 'decisions-ahead' and not entry['overview']
    )
    workstreams_panel = render_workstreams(catalog, timeline, brief, by_id)

    source_index = []
    html_upcoming = render_entries(upcoming, source_index, workstreams)
    html_events = render_entries(events, source_index, workstreams)
    template = Template((APP / 'timeline.html').read_text(encoding='utf-8'))
    dated = [item for item in events if item['sort_key'][0] == 1]
    history_range = f'{dated[-1]["timing_label"]} to {dated[0]["timing_label"]} · ' if dated else ''
    if dated and dated[-1]['timing_label'] == dated[0]['timing_label']:
        history_range = dated[0]['timing_label'] + ' · '
    edit_data = {entry['id']: entry_edit_data(entry) for entry in records}
    welcome = ''
    if landing:
        brand = re.search(r'<svg width="35".*?</svg>AyeLog', template.template)[0]
        welcome = (APP / 'welcome.html').read_text(encoding='utf-8').replace('$compass', brand)
    html = template.substitute(
        welcome=welcome,
        browser='' if demo else (APP / 'browser.js').read_text(encoding='utf-8').replace(
            '__INSTRUCTIONS_JSON__', json.dumps(folder_instructions()).replace('<', '\\u003c')),
        as_of='As of ' + day_label(summary['date']) if summary else 'Getting started', history_range=history_range,
        overview=render_brief(summary, by_id) if summary else '<p>What are you building, and what matters most right now?</p><button class="action" data-new="overview">Set your course</button>', upcoming_empty='' if not upcoming else ' hidden',
        current=workstreams_panel, questions=decisions_panel, entries=html_upcoming + html_events,
        source_index=''.join(source_index),
        kinds=''.join(f'<option>{kind}</option>' for kind in KINDS),
        workstreams=''.join(f'<option value="{uid}">{escape(name)}</option>' for uid, name in workstreams.items()),
        workstream_catalog=json.dumps(catalog, ensure_ascii=False).replace('<', '\\u003c'),
        editor_url=EDITOR_URL,
        offline_entries=json.dumps(edit_data, ensure_ascii=False).replace('<', '\\u003c'),
        theme=(APP / 'theme.css').read_text(encoding='utf-8').replace('voyage.jpg', inline_asset('voyage.jpg', 'image/jpeg')),
        onboard='' if demo else (APP / 'compose.html').read_text(encoding='utf-8'),
        demo_link='' if demo else '<button type="button" id="try-demo">Try demo</button>',
        demo_banner='' if not demo else (
            '<div class="demo-notice"><span>Fictional demo · Read only · 16 May 2026</span>'
            '<a href="index.html" id="exit-demo">Exit demo →</a></div>'),
        demo_payload='' if demo else base64.b64encode((APP / 'demo.html').read_bytes()).decode('ascii'),
        today='2026-05-16' if demo else '',

    )
    if landing:
        html = html.replace('<body>', '<body class="landing">', 1)
    return html


def build_html():
    check_log()
    records = [read_entry(path) for path in entry_files()]
    html = render_page(records, workstream_catalog())
    target = OUTPUT / HTML_NAME
    changed = write_if_changed(target, html)
    print(f'Built {target}' if changed else f'{target.name} is already current.')


def digest(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def git(repo, *args):
    result = subprocess.run(['git', '--no-optional-locks', '-C', str(repo), *args],
                            capture_output=True, check=True)
    return result.stdout.decode('utf-8', errors='replace').rstrip('\r\n')


def repo_snapshot(repo):
    status = git(repo, 'status', '--porcelain=v1', '-z', '--no-renames', '--untracked-files=all')
    pending = {}
    for row in filter(None, status.split('\0')):
        state, name = row[:2], row[3:]
        path = repo / name
        if path.name.lower() == 'desktop.ini':
            continue
        checksum = digest(path) if path.is_file() and path.resolve().is_relative_to(repo.resolve()) else None
        pending[name] = {'status': state, 'sha256': checksum}
    staged = git(repo, 'diff', '--cached', '--raw', '--full-index', '--no-renames', '-z')
    try:
        head = git(repo, 'rev-parse', '--verify', '--quiet', 'HEAD')
    except subprocess.CalledProcessError as error:
        if error.returncode != 1:
            raise
        # A newly initialized checkout can have useful files before its first commit.
        head = None
    branch = git(repo, 'rev-parse', '--abbrev-ref', 'HEAD') if head else git(repo, 'symbolic-ref', '--short', 'HEAD')
    return {'head': head, 'branch': branch,
            'working_files': pending, 'staged_diff': staged}



def check_location():
    for path in (DATA, WORK):
        if path.is_relative_to(APP) or any((p / '.git').exists() for p in (path, *path.parents)):
            raise ValueError(f'Choose a private location outside the app and Git repositories: {path}')
    if WORK.is_relative_to(DATA) or DATA.is_relative_to(WORK):
        raise ValueError('Keep state outside the personal log.')


def linked(path):
    return path.is_symlink() or path.is_junction()


def check_log():
    check_location()
    for path in (*entry_directories(), DATA / 'feedback', DATA / 'workstreams.md', DATA / 'AyeLog.md', DATA / HTML_NAME):
        if linked(path):
            raise ValueError(f'Unexpected link in personal log: {path}')
    if not (DATA / 'AyeLog.md').is_file():
        raise ValueError('Initialize your log with log.py init first.')
    for path in entry_files():
        if linked(path) or not path.is_file():
            raise ValueError(f'Expected a regular Markdown file: {path}')


def initialize():
    check_location()
    with write_lock():
        marker = DATA / 'AyeLog.md'
        if linked(marker):
            raise ValueError('Unexpected linked AyeLog marker.')
        if not marker.exists() and DATA.exists() and any(
                p.name.lower() not in ('desktop.ini', '.ds_store') for p in DATA.iterdir()):
            raise ValueError('Choose an empty directory or a synced log containing AyeLog.md.')
        for folder in (*entry_directories(), DATA / 'feedback'):
            if linked(folder):
                raise ValueError(f'Unexpected linked directory: {folder}')
            folder.mkdir(parents=True, exist_ok=True)
        instructions = folder_instructions()
        if not marker.exists():
            write_if_changed(DATA / 'workstreams.md', workstreams_markdown([]))
            write_if_changed(marker, instructions['AyeLog.md'])
        check_log()
        workstream_catalog()
        for name, text in instructions.items():
            if name == marker.name:
                continue
            try:
                with (DATA / name).open('xb') as handle:
                    handle.write(text.encode('utf-8'))
            except FileExistsError:
                continue  # Existing instructions belong to the owner.
    print(f'Log: {DATA}\nLocal state: {WORK}')


def check_candidate(path, candidate):
    records = [read_entry(p) for p in entry_files() if p != path] + [candidate]
    validate([e for e in records if e['folder'] == 'entries'], [e for e in records if e['folder'] != 'entries'])
    validate_allocations(workstream_catalog(), records)


def append_item(folder, key, content):
    if folder not in ('entries', *BRIEF_FOLDERS) or not re.fullmatch(UID_PATTERN, key):
        raise ValueError('Expected entries, current-position or decisions-ahead and a lowercase hyphenated ID.')
    path = DATA / folder / (key + '.md')
    with write_lock():
        check_log()
        event = read_entry(path, content)
        if path.exists():
            if read_entry(path)['current'] == event['current']:
                build_html()
                return 'Already present'
            raise FileExistsError(f'{key} exists. Review it before changing it.')
        check_candidate(path, event)
        with path.open('xb') as handle:
            handle.write(content)
        if path.read_bytes() != content:
            raise OSError('Verification failed. Re-read Markdown.')
        build_html()
    return 'Created'


def set_scope(uid, paths):
    with write_lock():
        scopes = read_json(CONFIG)
        if paths:
            if uid not in {item['uid'] for item in workstream_catalog()['items']}:
                raise ValueError('Create the workstream first. Use its UID from workstreams.md.')
            scopes[uid] = {}
            for value in paths:
                path = Path(value).expanduser().resolve(strict=True)
                if not path.is_dir() or any(path.is_relative_to(p) for p in (DATA, WORK)):
                    raise ValueError('Choose a project directory outside the log and state.')
                scopes[uid][str(path)] = 'git' if (path / '.git').exists() else 'folder'
        else:
            scopes.pop(uid, None)
        write_if_changed(CONFIG, json_text(scopes))
        print(json_text(scopes))


EXCLUDED = {'.git', 'node_modules', '.venv', '__pycache__', '.pytest_cache', 'desktop.ini', '.ds_store'}


def folder_files(root):
    def fail(error):
        raise error
    for parent, directories, files in os.walk(root, onerror=fail):
        directory = Path(parent)
        directories[:] = [name for name in directories if name.lower() not in EXCLUDED
                          and not linked(directory / name) and directory / name not in (DATA, WORK)]
        for name in files:
            path = directory / name
            if name.lower() not in EXCLUDED and not linked(path) and path.is_file():
                yield path


def inventory(root, kind):
    if not root.is_dir() or linked(root) or root.resolve() != root:
        raise ValueError(f'Source unavailable or redirected: {root}')
    if kind == 'git':
        if not (root / '.git').exists():
            raise ValueError(f'Missing checkout: {root}')
        repo = repo_snapshot(root)
        names = git(root, 'ls-files', '-z', '--cached', '--others', '--exclude-standard')
        paths = (root / name for name in names.split('\0') if name)
        files = {path.relative_to(root).as_posix(): digest(path) for path in paths
                 if path.name.lower() != 'desktop.ini' and path.is_file() and not linked(path)
                 and path.resolve().is_relative_to(root)}
        if repo != repo_snapshot(root):
            raise ValueError(f'Git state changed while scanning. Retry: {root}')
        return {'files': files, 'git': repo}
    if kind != 'folder':
        raise ValueError('Unknown scope type.')
    return {'files': {path.relative_to(root).as_posix(): digest(path) for path in folder_files(root)}}


def log_inventory():
    check_log()
    paths = [*entry_files(), DATA / 'workstreams.md', *(DATA / 'feedback').glob('*.md')]
    if any(linked(p) for p in paths):
        raise ValueError('Unexpected linked Markdown.')
    return {p.relative_to(DATA).as_posix(): digest(p) for p in paths}


def changes(before, after):
    return {'added': sorted(after.keys() - before.keys()), 'deleted': sorted(before.keys() - after.keys()),
            'modified': sorted(key for key in before.keys() & after.keys() if before[key] != after[key])}


def report_root(root, previous, current):
    result = changes(previous.get('files', {}), current['files'])
    if not previous:
        result['baseline'] = True
    if current.get('git') != previous.get('git'):
        old, new = previous.get('git', {}), current.get('git', {})
        start, end = old.get('head'), new.get('head')
        commits = []
        if start and start != end:
            try:
                git(root, 'cat-file', '-e', start + '^{commit}')
            except subprocess.CalledProcessError:
                result['history_unavailable'] = True
        if old and end and end != start and not result.get('history_unavailable'):
            commits = git(root, 'log', '--no-show-signature', '--format=%H%x09%aI%x09%s',
                          end, *(['^' + start] if start else [])).splitlines()
        result.update(previous_head=start, head=end, branch=new.get('branch'), commits=commits,
                      working_changes=changes(old.get('working_files', {}), new.get('working_files', {})),
                      staged_changed=old.get('staged_diff') != new.get('staged_diff'))
    return result


def scan(prepare):
    old = read_json(STATE)
    scopes = read_json(CONFIG)
    now = {'log': log_inventory(), 'workstreams': {}}
    report = {'baseline': not old, 'log': changes(old.get('log', {}), now['log']), 'workstreams': {}}
    known = {row['uid'] for row in workstream_catalog()['items']}
    prior = old.get('workstreams', {})
    for uid in sorted(scopes.keys() | prior.keys()):
        if uid in scopes and uid not in known:
            raise ValueError(f'Unknown workstream {uid}. Restore it or clear its scope.')
        roots, before = scopes.get(uid, {}), prior.get(uid, {})
        if roots:
            now['workstreams'][uid] = {}
        for name in sorted(roots.keys() | before.keys()):
            if name not in roots:
                change = {'scope_removed': True}
            else:
                current = inventory(Path(name), roots[name])
                now['workstreams'][uid][name] = current
                if before.get(name) == current:
                    continue
                change = report_root(Path(name), before.get(name, {}), current)
            report['workstreams'].setdefault(uid, {})[name] = change
    if prepare:
        import secrets
        prepared = json_text({'base': old, 'reviewed': now, 'nonce': secrets.token_hex(16)})
        token = hashlib.sha256(prepared.encode()).hexdigest()
        write_if_changed(PENDING / (token + '.json'), prepared)
        report['token'] = token
    print(json.dumps(report, indent=2))
    return report


def snapshot(token):
    if not re.fullmatch('[a-f0-9]{64}', token):
        raise ValueError('Use the exact prepared token.')
    path = PENDING / (token + '.json')
    if digest(path) != token:
        raise ValueError('Prepared snapshot changed. Prepare again.')
    value = read_json(path)
    if read_json(STATE) != value['base']:
        raise ValueError('Checkpoint changed. Prepare again.')
    return value


def review(token, acknowledge=False):
    with write_lock():
        prepared = snapshot(token)
        receipt = PENDING / (token + '.built')
        if not acknowledge:
            before = log_inventory()
            build_html()
            if before != log_inventory():
                raise ValueError('Log changed during build. Review again.')
            write_if_changed(receipt, json_text({'log': before, 'html': digest(DATA / HTML_NAME)}))
            return
        if read_json(receipt) != {'log': log_inventory(), 'html': digest(DATA / HTML_NAME)}:
            raise ValueError('Build with --reviewed TOKEN and check the current result first.')
        write_if_changed(STATE, json_text({**prepared['reviewed'], 'generation': token}))
        for path in PENDING.iterdir():
            if re.fullmatch(r'[a-f0-9]{64}\.(json|built)', path.name):
                path.unlink()
        print('Reviewed snapshot acknowledged.')


def feedback(topic=None, note=None):
    """Keep feedback append-only by default and surface repeated topics for discussion."""
    folder = DATA / 'feedback'
    if topic is not None:
        if not re.fullmatch(UID_PATTERN, topic) or not note or not note.strip():
            raise ValueError('Provide a lowercase hyphenated topic and a note.')
        note = note.strip().replace('\r\n', '\n')
        day = date.today().isoformat()
        key = hashlib.sha256(note.encode()).hexdigest()[:16]
        path = folder / f'{day}-{topic}-{key}.md'
        text = f'# {topic}\n\nDate: {day}\n\n{note}\n'
        with write_lock():
            if path.exists():
                if path.read_text(encoding='utf-8') != text:
                    raise FileExistsError('Feedback note has changed. Check the original.')
            else:
                with path.open('x', encoding='utf-8') as file:
                    file.write(text)
            print(path.name)
        return
    groups = {}
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() != '.md':
            continue
        if linked(path):
            raise ValueError('Unexpected linked feedback file.')
        content = path.read_text(encoding='utf-8-sig')
        heading = content.split('\n', 1)[0].removeprefix('# ').strip().casefold()
        groups.setdefault(heading or 'unclassified', []).append(path.name)
    return {key: {'count': len(value), 'files': value}
            for key, value in sorted(groups.items(), key=lambda pair: -len(pair[1]))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('init')
    commands.add_parser('paths')
    interview = commands.add_parser('interview')
    interview.add_argument('status', choices=INTERVIEWS, nargs='?')
    interview.add_argument('--expect', choices=INTERVIEWS)
    notes = commands.add_parser('feedback')
    notes.add_argument('topic', nargs='?')
    notes.add_argument('note', nargs='?')
    commands.add_parser('read').add_argument('id')
    commands.add_parser('build').add_argument('--reviewed')
    commands.add_parser('scan').add_argument('--prepare', action='store_true')
    commands.add_parser('ack').add_argument('token')
    scope = commands.add_parser('scope')
    scope.add_argument('uid')
    scope.add_argument('paths', nargs='*')
    append = commands.add_parser('append')
    append.add_argument('folder')
    append.add_argument('id')
    append.add_argument('markdown', type=Path)
    args = parser.parse_args()
    check_location()
    if args.command == 'paths':
        print(json_text(dict(log=str(DATA), state=str(WORK), scopes=read_json(CONFIG),
                             interview=interview_status(DATA) if (DATA / 'AyeLog.md').is_file() else None)))
    elif args.command == 'init':
        initialize()
        build()
    else:
        check_log()
        if args.command == 'interview':
            with write_lock():
                print(json_text(interview_status(DATA, args.status, args.expect)))
        elif args.command == 'feedback':
            report = feedback(args.topic, args.note)
            if report is not None:
                print(json_text(report))
        elif args.command == 'read':
            matches = [p for p in entry_files() if p.stem == args.id]
            if len(matches) != 1:
                raise ValueError('Expected one matching item.')
            item = read_entry(matches[0])
            print(json_text({'markdown': item['current'], 'revision': hashlib.sha256(item['raw']).hexdigest()}))
        elif args.command == 'build':
            review(args.reviewed) if args.reviewed else build()
        elif args.command == 'scope':
            set_scope(args.uid, args.paths)
        elif args.command == 'append':
            print(append_item(args.folder, args.id, args.markdown.read_bytes()))
        elif args.command == 'scan':
            with write_lock():
                scan(args.prepare)
        elif args.command == 'ack':
            review(args.token, True)


def run(command):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    try:
        command()
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(f'AyeLog: {error}') from error


if __name__ == '__main__':
    run(main)

