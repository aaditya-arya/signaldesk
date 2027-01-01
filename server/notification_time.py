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
    if event.get('canonical_sources'):
        verified=[]
        if provider in ('nse','bse','nse_sast') and published:
            try:
                verified.append((utc(published),provider))
            except (ValueError,TypeError):
                pass
        for source in event['canonical_sources']:
            if source.get('timestamp_conflicts') or source.get('timestamp_verification_status') in ('unresolved','date_only'):
                continue
            if source.get('source_sha256') and event.get('source_sha256') and source['source_sha256']!=event['source_sha256']:
                continue
            if source.get('provider') not in ('nse','bse','nse_sast') or not source.get('published_at'):continue
            try:verified.append((utc(source['published_at']),source['provider']))
            except (ValueError,TypeError):continue
        if verified:
            published,provider=min(verified)
            label=f'Published ({provider.upper()} feed)'
            published=published.isoformat()
    if (basis == 'official_date_only_conservative_bound' or event.get('timestamp_conflicts')
            or event.get('timestamp_verification_status') in ('date_only','unresolved','conflicting_publication_assertions')):
        published = None
    line=timing_line(label, published)
    if basis == 'publisher_feed_assertion_not_independently_verified':
        line += '\n<i>Publisher timestamp; earliest public disclosure not independently verified.</i>'
    return line
