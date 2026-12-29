"""Source publication timestamps for Telegram messages."""
from html import escape
from zoneinfo import ZoneInfo

from .public_research import utc

IST = ZoneInfo('Asia/Kolkata')


def time_in_ist(value):
    if value:
        try:
            return utc(value).astimezone(IST).strftime('%d %b %Y · %I:%M:%S %p IST')
        except (AttributeError, TypeError, ValueError):
            pass
    return 'time unavailable'


def timing_line(label, value):
    return f'<b>{escape(label)}</b> · {escape(time_in_ist(value))}'


def filing_publication_line(event):
    provider = event.get('provider')
    basis = event.get('publication_basis')
    if basis == 'publisher_document_timestamp':
        label = 'Published (publisher document)'
    elif provider in ('nse', 'bse'):
        label = f'Published ({provider.upper()} feed)'
    elif basis == 'publisher_feed_assertion_not_independently_verified':
        label = 'Published (publisher feed)'
    else:
        label = 'Published'
    published = event.get('original_published_at') or event.get('published_at')
    if (basis == 'official_date_only_conservative_bound' or event.get('timestamp_conflicts')
            or event.get('timestamp_verification_status') in ('date_only','unresolved','conflicting_publication_assertions')):
        published = None
    line=timing_line(label, published)
    if basis == 'publisher_feed_assertion_not_independently_verified':
        line += '\n<i>Publisher timestamp; earliest public disclosure not independently verified.</i>'
    return line
