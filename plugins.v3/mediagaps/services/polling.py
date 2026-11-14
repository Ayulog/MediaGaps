from ..domain.models import DomainError


def advance_watermark(previous, *, start, upper=None, complete, enqueued, persisted, contract_matches):
    if not all((complete, enqueued, persisted, contract_matches)): return previous
    return max(previous, upper if upper is not None else start)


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
