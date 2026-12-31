#!/usr/bin/env python3
"""Read-only GitHub Actions macOS allocation triage; never starts a rerun."""
import argparse
import json
import re
import shlex
import subprocess


ACQUISITION_ERROR = 'the job was not acquired by runner of type hosted even after multiple attempts'


def is_macos_hosted(job):
    labels = job.get('labels') or []
    return 'self-hosted' not in labels and any(
        re.fullmatch(r'(macos-(latest|\d+)(-intel)?|xcode-\d+)', label) for label in labels)


def unassigned(job):
    return (job.get('runner_id') == 0 and job.get('runner_name') == ''
            and job.get('steps') == [])


def classify(job, annotations=()):
    if not is_macos_hosted(job):
        return 'not-macos'
    if job.get('status') != 'completed':
        return 'waiting-for-runner' if unassigned(job) else 'active'
    if job.get('conclusion') != 'cancelled':
        return 'success' if job.get('conclusion') == 'success' else 'inspect-build'
    if not unassigned(job):
        return 'inspect-cancellation'
    if any(ACQUISITION_ERROR in (str(a.get('message', '')) + ' ' + str(a.get('title', ''))).lower()
           for a in annotations):
        return 'allocation-failure'
    return 'unassigned-unconfirmed'


def retry_command(repo, run_id, attempt, run_status, job, classification):
    # One immediate retry at most, always from the latest completed attempt.
    # The caller only prints commands; an operator must choose one and run it.
    if run_status != 'completed' or attempt != 1 or classification != 'allocation-failure':
        return None
    if not isinstance(job.get('id'), int) or job['id'] <= 0:
        return None
    return shlex.join(['gh', 'run', 'rerun', str(run_id), '--job', str(job['id']), '--repo', repo])


def api(path, paginate=False):
    args = ['gh', 'api']
    if paginate:
        args += ['--paginate', '--slurp']
    return json.loads(subprocess.check_output([*args, path], text=True))


def analyze(repo, run_id):
    prefix = f'repos/{repo}'
    run = api(f'{prefix}/actions/runs/{run_id}')
    attempt = run['run_attempt']
    pages = api(f'{prefix}/actions/runs/{run_id}/attempts/{attempt}/jobs?per_page=100', paginate=True)
    results = []
    for page in pages:
        for job in page['jobs']:
            if not is_macos_hosted(job):
                continue
            annotations = []
            if job.get('conclusion') == 'cancelled' and unassigned(job):
                # Extract only the numeric ID, never execute a URL supplied by metadata.
                match = re.fullmatch(r'https://api\.github\.com/repos/[^/]+/[^/]+/check-runs/(\d+)',
                                     job.get('check_run_url') or '')
                if match:
                    try:
                        annotation_pages = api(f'{prefix}/check-runs/{match[1]}/annotations?per_page=100', paginate=True)
                        annotations = [a for p in annotation_pages for a in p]
                    except (subprocess.CalledProcessError, ValueError):
                        # Missing check-run permission or data is not proof of capacity failure.
                        pass
            state = classify(job, annotations)
            results.append({'id': job['id'], 'name': job['name'], 'state': state,
                            'conclusion': job.get('conclusion'),
                            'retry_command': retry_command(repo, run_id, attempt, run['status'], job, state)})
    # Do not recommend stale commands if the run was restarted during inspection.
    latest = api(f'{prefix}/actions/runs/{run_id}')
    if latest['run_attempt'] != attempt or latest['status'] != run['status']:
        for result in results:
            result['retry_command'] = None
        return {'run': run_id, 'attempt': attempt, 'status': 'changed-during-inspection', 'jobs': results}
    return {'run': run_id, 'attempt': attempt, 'status': run['status'], 'jobs': results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run_id', type=int)
    parser.add_argument('--repo', default='evoll/EInkXT-Emu')
    args = parser.parse_args()
    if args.run_id <= 0 or not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', args.repo):
        parser.error('Expected a positive run ID and owner/repository')
    print(json.dumps(analyze(args.repo, args.run_id), indent=2))


if __name__ == '__main__':
    main()

