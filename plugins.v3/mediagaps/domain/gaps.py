from .models import Unit, eligibility


def report_units(expected, inventory, today, buffer_days=1, metadata_complete=True, verified_absent=(), ignored=(), covered=()):
    """Negative evidence requires coverage AND target recheck, even after a stable-looking offset scan."""
    expected = {unit: info for unit, info in expected}
    absent, ignored, covered = set(verified_absent), set(ignored), set(covered)
    # Out-of-range episodes taint their whole season; do not silently ignore them.
    for unit in inventory.evidence:
        if unit.title.media_type == 'tv' and unit not in expected:
            if any(u.title == unit.title and u.season == unit.season for u in expected):
                inventory.uncertain_seasons.add((unit.title.key, unit.season))
    rows = []
    for unit, info in sorted(expected.items()):
        qual = eligibility(info.get('date'), today, buffer_days)
        refs = inventory.evidence.get(unit, [])
        uncertain = inventory.uncertain(unit) or not metadata_complete or unit.key not in absent
        state = 'owned' if refs else ('unverified' if uncertain or qual != 'eligible' else 'missing')
        reasons = []
        if state == 'unverified':
            if qual != 'eligible': reasons.append('FUTURE_DATE' if qual=='future' else 'DATE_UNKNOWN')
            if not metadata_complete: reasons.append('METADATA_INCOMPLETE')
            if not inventory.complete: reasons.append('COVERAGE_INCOMPLETE')
            if unit.title.media_type in inventory.uncertain_types: reasons.append('IDENTITY_SCOPE_UNVERIFIED')
            if unit.title.key in inventory.uncertain_titles or (unit.title.key,unit.season) in inventory.uncertain_seasons:
                reasons.append('NUMBERING_SUSPECT')
            if unit.key not in absent: reasons.append('TARGET_RECHECK_REQUIRED')
        rows.append({'key': unit.key, 'media_source': unit.title.media_source,
                     'media_type': unit.title.media_type, 'media_id': unit.title.media_id,
                     'season': unit.season, 'episode': unit.episode, **info,
                     'eligibility': qual, 'inventory_state': state,
                     'evidence_refs': refs, 'version_count': None if refs else (0 if state == 'missing' else None),
                     'ignored': unit.key in ignored, 'covered': unit.key in covered,
                     'diagnostic_codes': reasons})
    return rows


def summary(rows, metadata_complete=True, inventory_complete=True):
    rows = list({r['key']: r for r in rows}.values())
    eligible = [r for r in rows if r['eligibility'] == 'eligible']
    count = lambda state: sum(r['inventory_state'] == state for r in eligible)
    e, h, m, q = len(eligible), count('owned'), count('missing'), count('unverified')
    ignored = sum(r['inventory_state'] == 'missing' and r.get('ignored') for r in eligible)
    covered = sum(r['inventory_state'] == 'missing' and r.get('covered') for r in eligible)
    return {'expected': e, 'owned': h, 'missing': m, 'unverified': q,
            'ignored': ignored, 'covered': covered,
            'actionable': sum(r['inventory_state'] == 'missing' and not r.get('ignored') and not r.get('covered') for r in eligible),
            'future': sum(r['eligibility'] == 'future' for r in rows),
            'unknown_date': sum(r['eligibility'] == 'unknown_date' for r in rows),
            'completion': h/e if e and not q and metadata_complete and inventory_complete else None}


def missing_seasons(rows):
    seasons = {}
    for row in rows:
        if row['media_type'] == 'tv' and row['eligibility'] == 'eligible':
            seasons.setdefault((row['media_source'], row['media_id'], row['season']), []).append(row)
    return [key for key, members in seasons.items() if members and all(r['inventory_state'] == 'missing' for r in members)]


def is_ignored(row, rules, group_key=None):
    for rule in rules:
        if not rule.get('active', True):
            continue
        if rule['kind'] == 'collection' and rule['target'] == group_key:
            return True
        if rule['kind'] == 'diagnostic':
            continue
        title = f"{row['media_source']}:{row['media_type']}:{row['media_id']}"
        candidates = {'title': title, 'unit': row['key'], 'season': f"{title}:{row['season']}"}
        if candidates.get(rule['kind']) == rule['target']:
            return True
    return False


def ignored_diagnostics(row, rules):
    active = {rule['target'] for rule in rules
              if rule.get('active', True) and rule.get('kind') == 'diagnostic'}
    return sorted(code for code in row.get('diagnostic_codes', []) if code in active)
