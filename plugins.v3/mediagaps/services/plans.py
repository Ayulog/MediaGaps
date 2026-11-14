from ..domain.actions import creation_options, required_capabilities
from ..domain.models import DomainError
try:
    from app.sdk.logging import logger
except Exception:  # unit-test/offline imports
    import logging
    logger = logging.getLogger('mediagaps')
from .ledger import digest, utcnow


class PlanService:
    ASYNC_THRESHOLD = 20

    def __init__(self, ledger, recheck, capabilities, context):
        self.ledger, self.recheck, self.capabilities, self.context = ledger, recheck, capabilities, context

    def _key(self, target):
        return f"{target['media_source']}:{target['media_type']}:{target['media_id']}:{target.get('season')}"

    def _risks(self, targets, intent, full):
        risks = {'host_followup'}
        if any(t.get('media_type') == 'tv' for t in targets):
            risks.add('future_season')
        if intent == 'upgrade':
            risks.update(('quality_baseline', 'transfer_settings'))
        if full:
            risks.add('full_season')
        return risks

    def _caps(self):
        value = self.capabilities
        return value() if callable(value) else value

    def _item(self, actor, target, intent, selection_mode, full):
        item = {'target_key': self._key(target), 'target': target, 'intent': intent,
                'selection_mode': selection_mode, 'status': 'BLOCKED_UNVERIFIED', 'options': {}}
        try:
            options = creation_options(target, intent, selection_mode, full)
            needed = required_capabilities(target, intent, selection_mode, full)
            caps = self._caps()
            if not all((caps.get(c) or {}).get('status') == 'verified' for c in needed):
                raise DomainError('CAPABILITY_UNAVAILABLE')
            check = self.recheck(actor, target, intent)
            item.update(status=check['status'], evidence=check.get('evidence'), options=options,
                        snapshot_hash=check.get('snapshot_hash'))
            if check.get('code'): item['code'] = check['code']
        except DomainError as exc:
            item['code'] = exc.code
        return item

    def prepare(self, actor, targets, intent, selection_mode=None, full=False):
        if not targets or len(targets) > 100: raise DomainError('INVALID_TARGET')
        unique, seen = [], set()
        for target in targets:
            key = self._key(target)
            if key not in seen:
                seen.add(key)
                unique.append(target)
        risks = self._risks(unique, intent, full)
        if len(unique) > self.ASYNC_THRESHOLD:
            return self.ledger.prepare(actor, self.context, [], risks, state='BUILDING', pending={
                'targets': unique, 'intent': intent, 'selection_mode': selection_mode,
                'full': full, 'cursor': 0,
            })
        items = [self._item(actor, target, intent, selection_mode, full) for target in unique]
        plan = self.ledger.prepare(actor, self.context, items, risks)
        logger.info(f'[MediaGaps] plan={plan["id"][:8]} action=prepare actor={actor.get("name")} items={len(items)} ready={sum(1 for i in items if i["status"]=="READY")} intent={intent}')
        return plan

    def tick(self):
        """Build at most one large plan target per scheduler slice."""
        for plan in self.ledger.store.list_all('plans'):
            if plan.get('state') == 'BUILDING':
                self.build_step(plan)
                return True
        return False

    def build_step(self, plan):
        with self.ledger.store.transaction() as tx:
            current = tx.get('plans', plan['id'])
            if not current or current.get('state') != 'BUILDING':
                return
            pending = current.get('pending') or {}
            targets = pending.get('targets') or []
            cursor = int(pending.get('cursor', 0))
            if cursor >= len(targets):
                current['state'] = 'READY'
                current['pending'] = None
                current['expires_at'] = self.ledger.clock() + self.ledger.ttl
                current['revision'] += 1
                tx.put('plans', current['id'], current)
                return
            target = targets[cursor]
            item = self._item(current['actor'], target, pending['intent'], pending.get('selection_mode'), pending.get('full', False))
            current.setdefault('items', []).append(item)
            pending['cursor'] = cursor + 1
            current['pending'] = pending
            current['revision'] += 1
            if pending['cursor'] >= len(targets):
                current['state'] = 'READY'
                current['pending'] = None
                current['expires_at'] = self.ledger.clock() + self.ledger.ttl
            tx.put('plans', current['id'], current)


class ActionService:
    def __init__(self, ledger, recheck, creator, reader, context, authorized, enabled,
                 capabilities=None):
        self.ledger, self.recheck, self.creator, self.reader = ledger, recheck, creator, reader
        self.context, self.authorized, self.enabled = context, authorized, enabled
        self.capabilities = capabilities

    def tick(self):
        """Execute at most one already-confirmed item per scheduler slice."""
        for action in self.ledger.store.list_all('actions'):
            for index, item in enumerate(action.get('items', [])):
                if item.get('state') == 'QUEUED':
                    self.execute_one(action['id'], index)
                    return True
        return False

    def execute_one(self, action_id, index=None):
        action = self.ledger.store.get('actions', action_id)
        if not action: raise DomainError('NOT_FOUND')
        if index is None:
            index = next((i for i, item in enumerate(action['items']) if item['state'] == 'QUEUED'), None)
            if index is None: return
        if action['items'][index]['state'] != 'QUEUED': return
        claimed = self.ledger.claim(action_id, index)
        if not claimed: return
        item = claimed['items'][index]
        logger.info(f'[MediaGaps] action={action_id[:8]} item={index} target={item.get("target_key")} phase=claimed')
        try:
            if not self.enabled() or claimed['context'] != self.context or not self.authorized(claimed['actor']):
                return self.ledger.finish(action_id, index, 'CONFLICT', 'RECONFIRM_REQUIRED')
            if self.capabilities and not self.capabilities(item):
                return self.ledger.finish(action_id, index, 'CONFLICT', 'CAPABILITY_REVOKED')
            check = self.recheck(claimed['actor'], item['target'], item['intent'])
            if check['status'].startswith('SKIPPED'):
                return self.ledger.finish(action_id, index, 'SKIPPED', check['status'])
            if check['status'] != 'READY' or check.get('snapshot_hash') != item.get('snapshot_hash'):
                return self.ledger.finish(action_id, index, 'CONFLICT', 'RECONFIRM_REQUIRED')
            before = self.reader.matching(item['target'])
            if before: return self.ledger.finish(action_id, index, 'CONFLICT', 'CONFLICT_EXISTING')
        except Exception:
            return self.ledger.finish(action_id, index, 'CONFLICT', 'RECHECK_FAILED')
        # Any exception after crossing the write boundary is ambiguous, including response loss.
        try:
            host_id, _ = self.creator.create_confirmed(claimed, item)
            after = self.reader.matching(item['target'])
            matching = [r for r in after if str(r['id']) == str(host_id)]
            if matching:
                row = matching[0]
                if any(row.get(k) != item['options'].get(k) for k in ('media_source', 'media_id', 'season', 'best_version', 'best_version_full')) or row.get('username') != claimed['actor']['name']:
                    return self.ledger.finish(action_id, index, 'CONFLICT', 'HOST_CONTRACT_MISMATCH', host_id)
            # Public v3.2.5 add may return an existing ID; no reliable creation receipt is exposed.
            evidence = {'matching_host_ids': [r.get('id') for r in after],
                        'matching_count': len(after),
                        'attribution': 'matching_subscription_observed' if after else 'no_matching_subscription'}
            return self.ledger.finish(action_id, index, 'UNKNOWN', 'CREATION_ATTRIBUTION_UNVERIFIED', host_id, evidence)
        except Exception:
            return self.ledger.finish(action_id, index, 'UNKNOWN', 'CREATE_RESULT_UNKNOWN')

    def reconcile(self, actor, action_id):
        action = self.ledger.store.get('actions', action_id)
        if not action or action['actor'] != actor: raise DomainError('NOT_FOUND')
        # Gather observations against the snapshot, then merge into the latest
        # record. Never write the old action back wholesale: a concurrent
        # cancel/finish/reconcile must not be lost or a revision rewound.
        observations = {}
        for index, item in enumerate(action.get('items', [])):
            if item['state'] != 'UNKNOWN':
                continue
            observed, history_ids = [], []
            try:
                observed = [r['id'] for r in self.reader.matching(item['target'])]
            except Exception:
                observations[index] = {'reconcile_code': 'UPSTREAM_UNAVAILABLE'}
                continue
            history = getattr(self.reader, 'history', None)
            if history:
                try:
                    history_ids = [r.get('id') for r in history(item['target'])]
                except Exception:
                    history_ids = []
            observations[index] = {'observed_host_ids': observed,
                                   'observed_history_ids': history_ids,
                                   'reconciled_at': utcnow()}
        if not observations:
            return action
        with self.ledger.store.transaction() as tx:
            current = tx.get('actions', action_id)
            if not current or current['actor'] != actor: raise DomainError('NOT_FOUND')
            for index, patch in observations.items():
                if index >= len(current.get('items', [])):
                    continue
                item = current['items'][index]
                if item.get('state') != 'UNKNOWN':
                    continue
                item.update(patch)
            current['revision'] = int(current.get('revision', 1)) + 1
            current.setdefault('reconcile_observed_at', utcnow())
            tx.put('actions', action_id, current)
            return current
