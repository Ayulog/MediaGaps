from .models import Unit, eligibility, _valid_year


def _candidate_year(unit, info):
    if unit.title.media_type == 'tv':
        return _valid_year(info.get('series_year')) or _valid_year(info.get('year')) or _valid_year(info.get('date'))
    return _valid_year(info.get('year')) or _valid_year(info.get('date'))


def report_units(expected, inventory, today, buffer_days=1, metadata_complete=True, verified_absent=(),
                 ignored=(), covered=(), season_mismatch_titles=(), allow_extra_episodes=False):
    """Negative evidence requires coverage AND target recheck, without mutating the input Inventory."""
    expected = {unit: info for unit, info in expected}
    absent, ignored, covered = set(verified_absent), set(ignored), set(covered)
    prior_uncertain_titles = set(inventory.uncertain_titles)
    mismatch_titles = set(season_mismatch_titles or ())
    effective_uncertain_titles = prior_uncertain_titles | mismatch_titles
    effective_uncertain_seasons = set(inventory.uncertain_seasons)
    expected_tv_seasons = {(u.title, u.season) for u in expected if u.title.media_type == 'tv'}
    # Out-of-range episodes taint their season in local calculation unless explicitly allowed.
    if not allow_extra_episodes:
        for unit in inventory.evidence:
            if unit.title.media_type == 'tv' and unit not in expected:
                if (unit.title, unit.season) in expected_tv_seasons:
                    effective_uncertain_seasons.add((unit.title.key, unit.season))
    rows = []
    for unit, info in sorted(expected.items()):
        qual = eligibility(info.get('date'), today, buffer_days)
        refs = inventory.evidence.get(unit, [])
        unit_year = _candidate_year(unit, info)
        type_uncertain = inventory.type_uncertain_for(unit.title.media_type, unit_year)
        inv_uncertain = (not inventory.complete or type_uncertain
                         or unit.title.key in effective_uncertain_titles
                         or (unit.title.key, unit.season) in effective_uncertain_seasons)
        uncertain = inv_uncertain or not metadata_complete or unit.key not in absent
        state = 'owned' if refs else ('unverified' if uncertain or qual != 'eligible' else 'missing')
        reasons = []
        if state == 'unverified':
            if qual != 'eligible': reasons.append('FUTURE_DATE' if qual=='future' else 'DATE_UNKNOWN')
            if not metadata_complete: reasons.append('METADATA_INCOMPLETE')
            if not inventory.complete: reasons.append('COVERAGE_INCOMPLETE')
            if type_uncertain: reasons.append('IDENTITY_SCOPE_UNVERIFIED')
            if unit.title.key in mismatch_titles: reasons.append('SEASON_NOT_IN_TMDB')
            if unit.title.key in prior_uncertain_titles or (unit.title.key, unit.season) in effective_uncertain_seasons:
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


class CompiledRules:
    """Pre-indexed active ignore rules for O(1) per-row lookups."""

    def __init__(self, rules):
        self.collection = set()
        self.season = set()
        self.title = set()
        self.unit = set()
        self.diagnostic = set()
        buckets = {
            'collection': self.collection,
            'season': self.season,
            'title': self.title,
            'unit': self.unit,
            'diagnostic': self.diagnostic,
        }
        for rule in rules or ():
            if not rule.get('active', True):
                continue
            bucket = buckets.get(rule.get('kind'))
            target = rule.get('target')
            if bucket is not None and target is not None:
                bucket.add(target)

    def is_row_ignored(self, row, group_key=None):
        if group_key is not None and group_key in self.collection:
            return True
        if not (self.title or self.unit or self.season):
            return False
        title = f"{row['media_source']}:{row['media_type']}:{row['media_id']}"
        if title in self.title or row['key'] in self.unit:
            return True
        return f"{title}:{row['season']}" in self.season

    def ignored_diagnostics(self, row):
        if not self.diagnostic:
            return []
        return sorted(code for code in row.get('diagnostic_codes', ()) if code in self.diagnostic)


def compile_rules(rules):
    return rules if isinstance(rules, CompiledRules) else CompiledRules(rules)


def is_ignored(row, rules, group_key=None):
    return compile_rules(rules).is_row_ignored(row, group_key)


def ignored_diagnostics(row, rules):
    return compile_rules(rules).ignored_diagnostics(row)
