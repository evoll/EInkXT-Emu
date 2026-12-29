#!/usr/bin/env python3
"""Explicit, persistent single-provider external macOS coordinator.

Run on one trusted host with a private persistent ledger and fresh verified
balances. No automatic fallback, retry or release publication. Authentication
is read from the selected provider's environment variable, never from settings.
"""
import argparse
from datetime import datetime, timezone, timedelta
import json
import os
from pathlib import Path
import re
from urllib.request import build_opener, Request
from urllib.error import HTTPError

from artifacts import version_for
from circleci_artifacts import UUID, NoRedirect, PROJECT, items
from codemagic_fetch import APP_ID, verify_identity
from ledger import Ledger
from github_ledger import GitHubLedger, GitHubStore
from request_plan import plan
from fallback_gate import require as require_fallback

CM_ID = re.compile(r'[a-zA-Z0-9_-]{1,128}')
TOKENS = {'circleci': 'CIRCLECI_TOKEN', 'codemagic': 'CODEMAGIC_API_TOKEN'}
CM_ACTIVE = {'initializing','queued','waiting','preparing','fetching','testing','building','publishing','finishing'}
CM_TERMINAL = {'finished':'success','failed':'failed','canceled':'cancelled','timeout':'failed','skipped':'cancelled'}


def fresh_settings(settings, now=None):
    now = now or datetime.now(timezone.utc)
    verified = datetime.fromisoformat(settings['verified_at'])
    if verified.tzinfo is None or not timedelta(0) <= now - verified <= timedelta(minutes=30):
        raise ValueError('Free-balance snapshot is stale or not time-zone aware')
    return settings['budgets'], settings['config']


def remote_id(provider, value):
    pattern = UUID if provider == 'circleci' else CM_ID
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError('Provider returned an invalid remote ID')
    return value


def submit(ledger, settings, minutes, ref, sha, transport, env, now=None, *, release_gate=None):
    budgets, config = fresh_settings(settings, now)
    request = plan(budgets, minutes, ref, sha, config)
    provider = request['provider']
    if provider == 'none':
        return request
    if ref != 'ci/runner-modernization':
        if release_gate is None:
            raise ValueError('Production fallback requires a verified GitHub release failure')
        release_gate(ref, sha)
    if provider == 'codemagic' and config.get('codemagic_app_id') != APP_ID:
        raise ValueError('Unexpected Codemagic app; no job submitted')
    token = env.get(TOKENS[provider])
    if not token:
        raise ValueError('Selected provider token absent; no job submitted')
    request = ledger.reserve(budgets, minutes, ref, sha, config, verified_at=settings["verified_at"])
    if request['provider'] != provider:
        raise RuntimeError('Reservation provider changed; reconcile ledger')
    request = ledger.begin_submission(ref, sha)
    try:
        response = transport(provider, request['method'], request['url'], token, request['body'])
        value = response.get('id') if provider == 'circleci' else response['data']['id']
        value = remote_id(provider, value)
    except Exception:
        # Even a timeout or non-2xx response may hide a successful POST. The
        # lock remains occupied; never retry the POST, or try another service.
        ledger.uncertain(ref, sha)
        raise RuntimeError('Submission uncertain; reconcile with provider; do not retry') from None
    ledger.submitted(ref, sha, value)
    return {'provider':provider,'remote_id':value,'state':'submitted','ref':ref,'sha':sha}


def circleci_status(get, run_id, ref, sha):
    pipeline = get(f'https://circleci.com/api/v2/pipeline/{run_id}')
    vcs = pipeline.get('vcs') or {}
    key = 'branch' if ref == 'ci/runner-modernization' else 'tag'
    if (pipeline.get('id') != run_id or pipeline.get('project_slug') != PROJECT or
            vcs.get('revision') != sha or vcs.get(key) != ref or vcs.get('tag' if key == 'branch' else 'branch')):
        raise ValueError('CircleCI pipeline identity or revision not verified')
    workflows = items(get(f'https://circleci.com/api/v2/pipeline/{run_id}/workflow'))
    if len(workflows) != 1 or workflows[0].get('name') != 'external-macos':
        raise ValueError('CircleCI workflow not yet verified')
    return {'success':'success','failed':'failed','canceled':'cancelled','error':'failed'}.get(workflows[0].get('status'))


def codemagic_status(get, run_id, ref, sha):
    data = get(f'https://codemagic.io/api/v3/builds/{run_id}')['data']
    if data.get('id') != run_id:
        raise ValueError('Codemagic build identity mismatch')
    status = data.get('status')
    if status in CM_ACTIVE:
        return None
    if status not in CM_TERMINAL:
        raise ValueError('Unknown Codemagic build status')
    # A terminal status alone cannot release the shared provider lock.
    # Use the same observed v3 identity checks as the package verifier.
    verify_identity(data, run_id, sha, ref)
    return CM_TERMINAL[status]


def reconcile(ledger, ref, sha, transport, env):
    version_for(ref, sha)
    row = ledger.get(ref, sha)
    if not row or row['state'] != 'submitted':
        raise ValueError('No identified outstanding run; reconcile manually')
    provider, run_id = row['provider'], row['remote_id']
    remote_id(provider, run_id)
    token = env.get(TOKENS[provider])
    if not token:
        raise ValueError('Selected provider token absent')
    def get(url):
        return transport(provider, 'GET', url, token, None)
    outcome = circleci_status(get, run_id, ref, sha) if provider == 'circleci' else codemagic_status(get, run_id, ref, sha)
    if outcome:
        ledger.finish(ref, sha, outcome, confirmed_remote_id=run_id)
    return {'provider':provider,'remote_id':run_id,'state':'terminal' if outcome else 'submitted','outcome':outcome,
            'packages_verified':False}


def reconcile_active(ledger, transport, env):
    active = ledger.active()
    if not active:
        return {"state": "idle"}
    if active["state"] != "submitted":
        # A crash/uncertain POST is never retried or automatically unlocked.
        return dict(active, requires_manual_reconciliation=True)
    return reconcile(ledger, active["ref"], active["sha"], transport, env)


def http(provider, method, url, token, body):
    # Match the exact endpoint families we use. No redirects, retries, or
    # credentials in URL/query. Only the API host receives an auth header.
    if provider == 'circleci':
        allowed = (method == 'POST' and url == 'https://circleci.com/api/v2/project/gh/evoll/EInkXT-Emu/pipeline' or
                   method == 'GET' and re.fullmatch(r'https://circleci\.com/api/v2/pipeline/[a-f0-9-]+(?:/workflow)?', url))
        header, expected = 'Circle-Token', 201
    elif provider == 'codemagic':
        allowed = (method == 'POST' and re.fullmatch(r'https://codemagic\.io/api/v3/apps/[a-zA-Z0-9_-]+/builds', url) or
                   method == 'GET' and re.fullmatch(r'https://codemagic\.io/api/v3/builds/[a-zA-Z0-9_-]+', url))
        header, expected = 'x-auth-token', 202
    else:
        raise ValueError('Unknown provider')
    if not allowed:
        raise ValueError('Unrecognized provider API endpoint')
    request = Request(url, method=method, headers={header:token,'Accept':'application/json','Content-Type':'application/json'},
                      data=json.dumps(body).encode() if body is not None else None)
    with build_opener(NoRedirect()).open(request, timeout=30) as response:
        if response.status != (expected if method == 'POST' else 200):
            raise ValueError('Unexpected provider HTTP status')
        return json.load(response)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    location = p.add_mutually_exclusive_group(required=True)
    location.add_argument('--ledger', type=Path)
    location.add_argument('--github-ledger', action='store_true')
    sub = p.add_subparsers(dest='command', required=True)
    sub.add_parser('init')
    sub.add_parser('status')
    sub.add_parser('reconcile-active')
    for cmd in ('submit','reconcile'):
        c = sub.add_parser(cmd)
        c.add_argument('--ref', required=True); c.add_argument('--sha', required=True)
        if cmd == 'submit':
            c.add_argument('--settings',type=Path,required=True)
            c.add_argument('--reserve-minutes',type=int,required=True)
            c.add_argument('--confirm-free-only',action='store_true',required=True)
            c.add_argument('--github-run-id', type=int, help='Exact completed GitHub release build run')
    args = p.parse_args()
    os.umask(0o077)
    if args.command == 'init':
        if args.github_ledger:
            p.error('Initialize the dedicated Git state branch explicitly; never reset remote state')
        if args.ledger.exists() or args.ledger.is_symlink():
            p.error('Ledger already exists; refusing to initialize over it')
        ledger = Ledger(args.ledger, initialize=True)
        ledger.close(); print('Persistent ledger initialized; no job submitted.'); return
    ledger = GitHubLedger(GitHubStore(os.environ.get('GH_TOKEN'))) if args.github_ledger else Ledger(args.ledger)
    try:
        if args.command == 'submit':
            result = submit(ledger, json.loads(args.settings.read_text()), args.reserve_minutes,
                            args.ref, args.sha, http, os.environ,
                            release_gate=lambda ref, sha: require_fallback(ref, sha, args.github_run_id))
        elif args.command == 'status':
            result = ledger.active() or {'state':'idle'}
        elif args.command == 'reconcile-active':
            result = reconcile_active(ledger,http,os.environ)
        else:
            result = reconcile(ledger,args.ref,args.sha,http,os.environ)
        print(json.dumps(result, indent=2))
    except HTTPError as e:
        p.exit(1,f'Provider read failed: HTTP {e.code}; no new job submitted.\n')
    except (ValueError,RuntimeError,KeyError,OSError,TypeError):
        p.exit(1,'Coordinator stopped; inspect persistent ledger before retry. No automatic fallback.\n')
    finally:
        ledger.close()


if __name__ == '__main__': main()

