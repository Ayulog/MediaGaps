from datetime import datetime, timezone
import hashlib
import json
import time
import uuid
from ..domain.actions import action_state
from ..domain.models import DomainError


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


def utcnow():
    return datetime.now(timezone.utc).isoformat()


class Ledger:
    def __init__(self, store, clock=time.time, ttl=120):
        self.store, self.clock, self.ttl = store, clock, ttl

    def prepare(self, actor, context, items, risk_ids, ttl=None, state='READY', pending=None):
        if (not items and state != 'BUILDING') or len(items) > 100:
            raise DomainError('INVALID_TARGET')
        plan = {'id': uuid.uuid4().hex, 'revision': 1, 'actor': actor, 'context': context,
                'scope_id': context.get('scope_id'), 'scope_revision': context.get('scope_revision'),
                'policy_revision': context.get('policy_revision'),
                'items': items, 'risk_ids': sorted(set(risk_ids)), 'pending': pending,
                'expires_at': self.clock()+(ttl or self.ttl),
                'state': state, 'created_at': utcnow()}
        with self.store.transaction() as tx: tx.put('plans', plan['id'], plan)
        return plan

    def confirm(self, actor, plan_id, revision, risks, key, context):
        try: uuid.UUID(key)
        except (ValueError, TypeError, AttributeError): raise DomainError('INVALID_IDEMPOTENCY_KEY')
        request_hash = digest([plan_id, revision, sorted(set(risks))])
        idem_key = digest([actor, key])
        with self.store.transaction() as tx:
            existing = tx.get('idempotency', idem_key)
            if existing:
                if existing['request_hash'] != request_hash: raise DomainError('IDEMPOTENCY_MISMATCH')
                return tx.get('actions', existing['action_id'])
            plan = tx.get('plans', plan_id)
            if not plan or plan['actor'] != actor: raise DomainError('NOT_FOUND')
            if plan.get('state') == 'BUILDING': raise DomainError('PLAN_BUILDING')
            if plan['revision'] != revision or plan['state'] != 'READY' or plan['expires_at'] <= self.clock():
                raise DomainError('STALE_PLAN')
            if plan['context'] != context: raise DomainError('SCOPE_CHANGED')
            if sorted(set(risks)) != plan['risk_ids']: raise DomainError('RISK_CONFIRMATION_REQUIRED')
            ready = [i for i in plan['items'] if i['status'] == 'READY']
            if not ready: raise DomainError('NO_READY_ITEMS')
            for item in ready:
                lock = tx.get('target_locks', item['target_key'])
                if lock: raise DomainError('ACTION_UNRESOLVED')
            action_id = uuid.uuid4().hex
            action = {'id': action_id, 'actor': actor, 'plan_id': plan_id, 'plan_revision': revision,
                      'context': context, 'confirmed_risk_ids': plan['risk_ids'], 'approved_request_hash': request_hash,
                      'confirmed_at': utcnow(), 'revision': 1, 'items': []}
            for item in plan['items']:
                entry = dict(item, state='QUEUED' if item['status'] == 'READY' else ('SKIPPED' if item['status'].startswith('SKIPPED') else 'CONFLICT'))
                action['items'].append(entry)
                if entry['state'] == 'QUEUED': tx.put('target_locks', entry['target_key'], {'action_id': action_id})
            action['state'] = action_state(i['state'] for i in action['items'])
            plan['state'] = 'CONSUMED'
            tx.put('plans', plan_id, plan)
            tx.put('actions', action_id, action)
            tx.put('idempotency', idem_key, {'request_hash': request_hash, 'action_id': action_id,
                                             'created_at': utcnow()})
            return action

    def claim(self, action_id, index):
        with self.store.transaction() as tx:
            action = tx.get('actions', action_id)
            item = action['items'][index]
            if item['state'] != 'QUEUED': return None
            item['state'], item['started_at'] = 'RUNNING', utcnow()
            action['revision'] += 1
            action['state'] = action_state(i['state'] for i in action['items'])
            tx.put('actions', action_id, action)
            return action

    def finish(self, action_id, index, state, code, host_id=None, evidence=None):
        if state not in ('CREATED', 'SKIPPED', 'CONFLICT', 'FAILED', 'UNKNOWN'): raise DomainError('INVALID_STATE')
        with self.store.transaction() as tx:
            action = tx.get('actions', action_id)
            item = action['items'][index]
            if item['state'] not in ('RUNNING', 'UNKNOWN'): raise DomainError('INVALID_STATE')
            item.update(state=state, code=code, host_id=host_id, updated_at=utcnow())
            if evidence is not None:
                item['evidence'] = evidence
            if state != 'UNKNOWN': tx.remove('target_locks', item['target_key'])
            action['revision'] += 1
            action['state'] = action_state(i['state'] for i in action['items'])
            tx.put('actions', action_id, action)
            return action

    def cancel_pending(self, actor, action_id, revision):
        with self.store.transaction() as tx:
            action = tx.get('actions', action_id)
            if not action or action['actor'] != actor: raise DomainError('NOT_FOUND')
            if action['revision'] != revision: raise DomainError('STALE_PLAN')
            for item in action['items']:
                if item['state'] == 'QUEUED':
                    item['state'] = 'CANCELLED'
                    tx.remove('target_locks', item['target_key'])
            action['revision'] += 1
            action['state'] = action_state(i['state'] for i in action['items'])
            tx.put('actions', action_id, action)
            return action

    def recover(self):
        # RUNNING is ambiguous after a crash. Never automatically resend it.
        offset = 0
        while True:
            actions = self.store.list('actions', 100, offset)
            if not actions: break
            for action in actions:
                for index, item in enumerate(action['items']):
                    if item['state'] == 'RUNNING': self.finish(action['id'], index, 'UNKNOWN', 'PROCESS_INTERRUPTED')
            offset += len(actions)
