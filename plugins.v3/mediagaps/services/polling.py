from datetime import datetime, timezone
from ..domain.models import DomainError


def _parse_iso_utc(value):
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith(('Z', 'z')):
        text = text[:-1] + '+00:00'
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def advance_watermark(previous, *, start, upper=None, complete, enqueued, persisted, contract_matches):
    if not all((complete, enqueued, persisted, contract_matches)):
        return previous
    candidate = upper if upper is not None else start
    if not previous:
        return candidate
    if not candidate:
        return previous
    prev_dt = _parse_iso_utc(previous)
    cand_dt = _parse_iso_utc(candidate)
    if prev_dt is not None and cand_dt is not None:
        return candidate if cand_dt >= prev_dt else previous
    return max(previous, candidate)


def enqueue_dirty(tx, target, limit=10000):
    current = tx.get('dirty', target, {'target': target, 'revision': 0})
    if current['revision'] == 0 and len(tx.list('dirty', limit+1)) >= limit:
        tx.put('state', 'reconcile_required', {'required': True})
        return False
    current['revision'] += 1
    tx.put('dirty', target, current)
    return True


def complete_dirty(tx, target, revision):
    current = tx.get('dirty', target)
    if current and current['revision'] <= revision: tx.remove('dirty', target)


def validate_page(payload, offset, expected_total=None):
    if not isinstance(payload, dict) or not isinstance(payload.get('Items'), list):
        raise DomainError('UPSTREAM_INVALID_PAGE')
    total = payload.get('TotalRecordCount')
    if type(total) is not int or total < 0: raise DomainError('UPSTREAM_INVALID_TOTAL')
    if expected_total is not None and total != expected_total: raise DomainError('PAGINATION_DRIFT')
    if not payload['Items'] and offset < total: raise DomainError('PAGINATION_INCOMPLETE')
    if offset + len(payload['Items']) > total: raise DomainError('UPSTREAM_INVALID_TOTAL')
    ids = [str(i.get('Id', '')) for i in payload['Items'] if isinstance(i, dict)]
    if len(ids) != len(payload['Items']) or not all(ids) or len(ids) != len(set(ids)):
        raise DomainError('PAGINATION_DRIFT')
    return total
