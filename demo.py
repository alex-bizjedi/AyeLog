"""Build the read-only sample entirely from fictional, in-memory Markdown."""
from pathlib import Path
import log


def sample():
    streams = [('studio', 'Tideprint Studio', 'Small batches of hand-printed coastal maps'),
               ('classes', 'Sunday Workshops', 'Teach printmaking to small groups'),
               ('letter', 'The Harbour Letter', 'A monthly newsletter for local makers')]
    catalog = log.workstream_catalog(log.workstreams_markdown([
        dict(uid=uid, name=name, description=scope, owner='Mira') for uid, name, scope in streams]))
    records = []

    def add(folder, key, text, previous=None):
        versions = [] if not previous else [{'saved_at': '2026-05-16T10:00:00+00:00', 'markdown': previous}]
        raw = log.with_entry_versions(text, versions)
        records.append(log.read_entry(Path(folder) / (key + '.md'), raw, example=True))

    def event(key, stream, timing, kind, title, body, evidence, locator, *, plan=False, correction=None):
        head = 'when' if plan else 'date'
        fields = f'{head}: {timing}\nkind: {kind}\nworkstream: {stream}'
        text = f'---\n{fields}\n---\n\n# {title}\n\n{body}\n\n## Evidence\n\n{evidence}\n\n### Sources\n\n- **Record** {locator}\n  {timing} · {key}\n'
        previous = None
        if correction:
            previous = text.replace('18 paid orders', '20 orders').replace(evidence, 'First count before reconciliation.')
            text = text.replace('---\n', '---\nhuman_edited: 2026-05-16T10:00:00+00:00\nstarred: true\n', 1)
        add('entries', key, text, previous)

    event('first-map', 'studio', '2026-04-04', 'Delivery', 'Printed 30 harbour maps',
          'I printed the first batch by hand. I can make ten more per week without delaying classes.',
          'Materials cost 6 per print. Two prints are reserved for display.', 'Studio ledger, batch 01')
    event('letter-poll', 'letter', '2026-04-18', 'Finding', 'Readers want a printmaking class',
          'Twelve readers picked a beginner class in the spring poll. I need bookings to confirm demand.',
          '12 of 37 respondents chose a class. The poll did not include prices.', 'April poll export')
    event('small-class', 'classes', '2026-04-22', 'Decision', 'Cap the pilot at six seats',
          'Each student needs time at the press. I chose one small group before I commit to a longer lease.',
          'Two presses fit the studio. The room is available for two Sundays.', 'Venue notes, room plan')
    event('letter-launch', 'letter', '2026-05-02', 'Delivery', 'Sent the studio invitation',
          'The May issue linked to both the map shop and the workshop booking form.',
          'The booking link received 15 clicks. The shop link received 42.', 'May issue click report')
    event('pilot-class', 'classes', '2026-05-10', 'Finding', 'All six workshop seats filled',
          'Six people attended. Four more joined a waiting list, so a second class may be worthwhile.',
          'The pilot covered room hire. Preparation took three hours longer than planned.', 'Sunday attendance sheet')
    event('map-sales', 'studio', '2026-05-15', 'Finding', 'The first batch reached 18 paid orders',
          'I have ten sellable prints left. A gallery wants twelve, which would mean another print run.',
          'The order export included two unpaid reservations. I excluded those from paid sales.', 'Shop reconciliation, rows 1–20', correction=True)
    event('gallery-call', 'studio', '2026-05-18', 'Plan', 'Confirm the gallery’s terms',
          'Ask whether the gallery can accept two deliveries and who covers returns.',
          'The buyer agreed to a call, not a purchase.', 'Calendar invitation', plan=True)
    event('waitlist', 'classes', 'Soon', 'Plan', 'Check the waiting list',
          'Ask all four people whether the next Sunday works before reserving the room.',
          'The studio needs three paid seats to break even.', 'Pilot budget', plan=True)
    event('sponsor', 'letter', 'Later', 'Proposal', 'Try a sponsor slot',
          'Consider one local sponsor if the next issue retains its readers.',
          'No sponsor has agreed to terms.', 'Newsletter ideas', plan=True)

    def brief(key, title, body, links, order=1, question=False):
        folder = 'decisions-ahead' if question else 'current-position'
        date = 'date: 2026-05-16\n' if key == 'position-summary' else ''
        add(folder, key, f'---\n{date}order: {order}\nrelated: {links}\n---\n\n# {title}\n\n{body}\n')

    brief('position-summary', 'Summary',
          'The first workshop sold out and **18 maps** have sold. I have one free Sunday left. Should I spend it printing for the gallery or teaching a second class?\n\nThe newsletter brought in both audiences. I’ll check the gallery terms and waiting list before booking the room.',
          'map-sales, pilot-class, letter-launch')
    brief('position-studio', 'Ten maps in stock', 'A gallery order would require a second batch.', 'first-map, map-sales, gallery-call')
    brief('position-classes', 'Four people waiting', 'Confirm interest at the new price before paying for the room.', 'pilot-class, waitlist')
    brief('position-letter', 'A new source of bookings', 'Track actual orders next month alongside clicks.', 'letter-poll, letter-launch')
    brief('gallery-terms', 'Accept the gallery order?', 'Only accept if a split delivery works and the wholesale price covers the extra printing day.', 'map-sales, gallery-call', question=True)
    brief('second-sunday', 'Run another Sunday class?', 'Book the room if three people commit and the gallery can wait. Otherwise offer a June date.', 'pilot-class, waitlist', order=2, question=True)
    return log.render_page(records, catalog, demo=True)


if __name__ == '__main__':
    log.write_if_changed(log.APP / 'demo.html', sample())
    log.write_if_changed(log.APP / 'index.html', log.render_page([], log.workstream_catalog('# Workstreams\n'), landing=True))
