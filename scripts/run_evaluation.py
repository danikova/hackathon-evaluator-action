#!/usr/bin/env python3
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Dict, List


def build_url(base: str, endpoint: str) -> str:
    if not base.endswith('/'):
        base += '/'
    return urllib.parse.urljoin(base, endpoint)


def post_json(url: str, payload: Dict, token: str = '') -> Dict:
    data = json.dumps(payload).encode('utf-8')
    headers = {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
    }
    if token.strip():
        headers['Authorization'] = f'Bearer {token.strip()}'

    req = urllib.request.Request(url=url, data=data, headers=headers, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = resp.read().decode('utf-8', errors='replace')
            if not body:
                return {}
            try:
                return json.loads(body)
            except Exception:
                return {'raw': body}
    except urllib.error.HTTPError as e:
        err_body = e.read().decode('utf-8', errors='replace')
        raise RuntimeError(f'HTTP {e.code} calling {url}: {err_body}') from e
    except urllib.error.URLError as e:
        raise RuntimeError(f'Network error calling {url}: {e}') from e


def discover_task_folders(root: str) -> List[str]:
    excluded = {'.git', '.github'}
    task_folders: List[str] = []

    for item in sorted(os.listdir(root)):
        full = os.path.join(root, item)
        if not os.path.isdir(full) or item in excluded:
            continue
        if os.path.isfile(os.path.join(full, 'main.py')):
            task_folders.append(item)

    return task_folders


def run_task(folder: str, timeout_seconds: int) -> Dict:
    started = time.time()

    try:
        proc = subprocess.run(
            [sys.executable, 'main.py'],
            cwd=folder,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        execution_time = time.time() - started
        result = {
            'output': proc.stdout,
            'stderr': proc.stderr,
            'returncode': proc.returncode,
            'execution_time': execution_time,
        }
    except subprocess.TimeoutExpired as e:
        execution_time = time.time() - started
        result = {
            'output': e.stdout or '',
            'stderr': ((e.stderr or '') + '\nTimeout exceeded').strip(),
            'returncode': 124,
            'execution_time': execution_time,
        }

    result_file = os.path.join(folder, 'result.json')
    with open(result_file, 'w', encoding='utf-8') as f:
        json.dump(result, f, sort_keys=True, indent=2)

    return result


def main() -> int:
    root = os.getcwd()
    backend_url = os.getenv('BACKEND_URL', '').strip()
    backend_token = os.getenv('BACKEND_TOKEN', '').strip()
    timeout_seconds = int(os.getenv('TIMEOUT_SECONDS', '5'))
    repository = os.getenv('GITHUB_REPOSITORY', '').strip()
    run_id = os.getenv('GITHUB_RUN_ID', '').strip()
    sha = os.getenv('GITHUB_SHA', '').strip()

    if not backend_url:
        print('BACKEND_URL is required', file=sys.stderr)
        return 2

    task_folders = discover_task_folders(root)
    if not task_folders:
        print('No task folders with main.py were found.', file=sys.stderr)
        return 2

    started_body = {
        'meta': {
            'repository': repository,
            'run_id': run_id,
        }
    }

    post_json(build_url(backend_url, 'github-bot-started/'), started_body, backend_token)

    tasks: Dict[str, Dict] = {}
    for folder in task_folders:
        print(f'Running task: {folder}')
        tasks[folder] = run_task(folder, timeout_seconds)

    finished_body = {
        'meta': {
            'repository': repository,
            'run_id': run_id,
            'sha': sha,
        },
        'tasks': tasks,
    }

    post_json(build_url(backend_url, 'github-bot-finished/'), finished_body, backend_token)
    print('Evaluation finished successfully.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
