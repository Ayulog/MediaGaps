from .models import DomainError


def action_state(states):
    states = list(states)
    if not states:
        raise DomainError('INVALID_TARGET')
    if all(s == 'CANCELLED' for s in states): return 'CANCELLED'
    if all(s == 'QUEUED' for s in states): return 'QUEUED'
    if any(s in ('RUNNING', 'QUEUED') for s in states): return 'RUNNING'
    if 'UNKNOWN' in states: return 'RECONCILING'
    if all(s in ('CREATED', 'SKIPPED') for s in states): return 'COMPLETED'
    return 'COMPLETED_WITH_ERRORS'


def required_capabilities(target, intent, selection_mode=None, full=False):
    capability = ('create_movie_gap' if target['media_type'] == 'movie' else 'create_season_gap') if intent == 'fill_gap' else ('upgrade_movie' if target['media_type'] == 'movie' else 'upgrade_season')
    needed = [capability, 'authorization', 'read_subscriptions', 'target_recheck']
    if target['media_type'] == 'tv':
        if selection_mode != 'follow_season':
            needed.append('selected_only')
        else:
            needed.append(('upgrade_' if intent == 'upgrade' else '') + 'follow_season')
    if full:
        needed.append('best_version_full')
    return needed


def capability_status(capabilities, name):
    row = (capabilities or {}).get(name) or {}
    return row.get('status') == 'verified', row


def creation_options(target, intent, selection_mode=None, full=False):
    if intent not in ('fill_gap', 'upgrade'):
        raise DomainError('INVALID_TARGET')
    result = {'media_source': target['media_source'], 'media_id': target['media_id'],
              'title': target['title'], 'year': str(target.get('year') or ''),
              'best_version': int(intent == 'upgrade'), 'best_version_full': int(intent == 'upgrade' and full)}
    if target['media_type'] == 'tv':
        if type(target.get('season')) is not int or target['season'] < 0:
            raise DomainError('INVALID_RANGE')
        if selection_mode != 'follow_season':
            raise DomainError('CAPABILITY_UNAVAILABLE', '精确选集和冻结范围尚未验证；不会扩大为整季')
        result['season'] = target['season']
    elif full or selection_mode:
        raise DomainError('INVALID_RANGE')
    return result
