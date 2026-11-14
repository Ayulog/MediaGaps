"""Read-only audit of the published generation; counts never imply verified absence."""
from collections import Counter
from ..domain.gaps import summary


def validate_report(store, subscription_enabled=False):
    active = store.get('state', 'active')
    if not active: return None
    generation = active['generation']
    inventory_generation = active.get('inventory_generation', generation)
    types, fields, item_count = Counter(), Counter(), 0
    offset = 0
    while True:
        items = store.list('items:'+inventory_generation, 1000, offset)
        if not items: break
        for item in items:
            item_count += 1
            types[item.get('Type', 'unknown')] += 1
            if item.get('Type') in ('Movie', 'Episode'):
                if item.get('LocationType') is None: fields['location_type_missing'] += 1
        offset += len(items)
    groups = store.list('groups:'+generation, 100000)
    diagnostics = store.get('diagnostics', generation, {'items':[]})['items']
    task = next((t for t in store.list_all('tasks') if t['generation'] == generation), {})
    rows = [r for g in groups if not g['historical'] for r in g['rows']]
    totals = summary(rows, active['metadata_complete'], active['coverage'] == 'complete')
    unresolved = {r['key']:r for r in rows if r['eligibility']=='eligible' and r['inventory_state']=='unverified'}
    return {'generation': generation, 'inventory_generation': inventory_generation,
            'inventory_items': item_count, 'item_types': dict(types), 'field_warnings': dict(fields),
            'library_count': len(active.get('libraries', [])),
            'inventory_pages_finished': task.get('library_index') == len(task.get('libraries', [])) and bool(task.get('libraries')),
            'groups': len(groups), 'group_types': dict(Counter(g['key'].split(':')[0] for g in groups)),
            'unique_units': len({r['key'] for r in rows}), 'summary': totals,
            'diagnostic_counts': dict(Counter(d['code'] for d in diagnostics)),
            'existence_contract': active.get('existence_contract','explicit-location-type'),
            'negative_evidence': active.get('negative_evidence'),
            'unverified_by_type': dict(Counter(r['media_type'] for r in unresolved.values())),
            'unverified_reasons': dict(Counter(code for r in unresolved.values() for code in r.get('diagnostic_codes',[]))),
            'metadata_complete': active['metadata_complete'], 'metadata_errors': task.get('errors', []),
            'metadata_processed': task.get('metadata_done', 0), 'requests': task.get('requests', 0),
            'subscription_enabled': bool(subscription_enabled),
            'count_invariant': totals['expected'] == totals['owned'] + totals['missing'] + totals['unverified']}
