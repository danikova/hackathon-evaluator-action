#!/usr/bin/env python3
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List


def build_url(base: str, endpoint: str) -> str:
    if not base.endswith('/'):
        base += '/'
    return urllib.parse.urljoin(base, endpoint)


def request_json(method: str, url: str, payload: Dict[str, Any] | None = None, token: str = '') -> Dict[str, Any]:
    data = None
    if payload is not None:
        data = json.dumps(payload).encode('utf-8')

    headers = {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
    }
    if token.strip():
        headers['Authorization'] = f'Bearer {token.strip()}'

    req = urllib.request.Request(url=url, data=data, headers=headers, method=method)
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


def post_json(url: str, payload: Dict[str, Any], token: str = '') -> Dict[str, Any]:
    return request_json('POST', url, payload, token)


def get_json(url: str, token: str = '') -> Dict[str, Any]:
    return request_json('GET', url, None, token)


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


def read_local_input_case(folder: str) -> Dict[str, str] | None:
    input_path = os.path.join(folder, 'input.txt')
    if not os.path.isfile(input_path):
        return None

    with open(input_path, 'r', encoding='utf-8') as f:
        content = f.read()

    return {
        'case_key': 'local_input_txt',
        'input_content': content,
        'source': 'local',
    }


def fetch_remote_input_cases(
    backend_url: str,
    task_name: str,
    eval_token: str,
) -> List[Dict[str, str]]:
    query = urllib.parse.urlencode({'task': task_name})
    url = build_url(backend_url, f'eval-inputs/?{query}')
    payload = get_json(url, eval_token)
    items = payload.get('inputs', [])

    result: List[Dict[str, str]] = []
    for idx, item in enumerate(items):
        case_key = str(item.get('case_key', '')).strip() or f'case_{idx + 1}'
        result.append({
            'case_key': case_key,
            'input_content': str(item.get('input_content', '')),
            'source': 'remote',
        })
    return result


def load_task_input_cases(
    folder: str,
    task_name: str,
    backend_url: str,
    eval_token: str,
) -> List[Dict[str, str]]:
    try:
        remote_cases = fetch_remote_input_cases(
            backend_url=backend_url,
            task_name=task_name,
            eval_token=eval_token,
        )
        if remote_cases:
            return remote_cases
        print(f'[warn] no remote inputs found for {task_name}, using local input.txt fallback', file=sys.stderr)
    except RuntimeError as err:
        print(f'[warn] failed to fetch remote inputs for {task_name}, using local input.txt fallback: {err}', file=sys.stderr)

    local_case = read_local_input_case(folder)
    if local_case is not None:
        return [local_case]

    return [{
        'case_key': 'empty',
        'input_content': '',
        'source': 'fallback',
    }]


def run_task_case(folder: str, input_content: str, timeout_seconds: int) -> Dict[str, Any]:
    started = time.time()
    input_path = os.path.join(folder, 'input.txt')
    had_original = os.path.isfile(input_path)
    original_data = ''

    if had_original:
        with open(input_path, 'r', encoding='utf-8') as f:
            original_data = f.read()

    with open(input_path, 'w', encoding='utf-8') as f:
        f.write(input_content)

    try:
        proc = subprocess.run(
            [sys.executable, 'main.py'],
            cwd=folder,
            input=input_content,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        execution_time = time.time() - started
        return {
            'output': proc.stdout,
            'stderr': proc.stderr,
            'returncode': proc.returncode,
            'execution_time': execution_time,
        }
    except subprocess.TimeoutExpired as e:
        execution_time = time.time() - started
        return {
            'output': e.stdout or '',
            'stderr': ((e.stderr or '') + '\nTimeout exceeded').strip(),
            'returncode': 124,
            'execution_time': execution_time,
        }
    finally:
        if had_original:
            with open(input_path, 'w', encoding='utf-8') as f:
                f.write(original_data)
        else:
            try:
                os.remove(input_path)
            except FileNotFoundError:
                pass


def aggregate_task_result(task_name: str, case_results: List[Dict[str, Any]]) -> Dict[str, Any]:
    total = len(case_results)
    passed = 0
    sum_time = 0.0
    has_timeout = False

    compact_cases: List[Dict[str, Any]] = []
    for case in case_results:
        rc = int(case['returncode'])
        stderr = str(case.get('stderr', ''))
        exec_time = float(case.get('execution_time', 0.0))
        sum_time += exec_time

        is_pass = rc == 0 and stderr.strip() == ''
        if is_pass:
            passed += 1
        if rc == 124:
            has_timeout = True

        compact_cases.append({
            'case_key': case['case_key'],
            'source': case.get('source', ''),
            'returncode': rc,
            'execution_time': round(exec_time, 6),
            'stderr': stderr,
            'output': case.get('output', ''),
            'pass': is_pass,
        })

    average_score = (float(passed) / float(total)) if total > 0 else 0.0
    average_execution_time = (sum_time / float(total)) if total > 0 else 0.0

    if passed == total:
        returncode = 0
        stderr = ''
    elif has_timeout:
        returncode = 124
        stderr = f'{total - passed}/{total} cases failed (at least one timeout)'
    else:
        returncode = 1
        stderr = f'{total - passed}/{total} cases failed'

    summary = {
        'task': task_name,
        'average_score': round(average_score, 6),
        'cases_total': total,
        'cases_passed': passed,
        'average_execution_time': round(average_execution_time, 6),
        'cases': compact_cases,
    }

    return {
        'output': json.dumps(summary, sort_keys=True),
        'stderr': stderr,
        'returncode': returncode,
        'execution_time': average_execution_time,
    }


def run_task(
    folder: str,
    backend_url: str,
    eval_token: str,
    timeout_seconds: int,
) -> Dict[str, Any]:
    cases = load_task_input_cases(
        folder=folder,
        task_name=folder,
        backend_url=backend_url,
        eval_token=eval_token,
    )

    print(f'  cases loaded: {len(cases)}')

    results: List[Dict[str, Any]] = []
    for case in cases:
        case_key = case['case_key']
        print(f'  running case: {case_key} ({case.get("source", "")})')
        case_result = run_task_case(folder, case['input_content'], timeout_seconds)
        case_result['case_key'] = case_key
        case_result['source'] = case.get('source', '')
        results.append(case_result)

    aggregated = aggregate_task_result(folder, results)

    result_file = os.path.join(folder, 'result.json')
    with open(result_file, 'w', encoding='utf-8') as f:
        json.dump(
            {
                'aggregated': aggregated,
                'cases': results,
            },
            f,
            sort_keys=True,
            indent=2,
        )

    return aggregated


def main() -> int:
    root = os.getcwd()
    backend_url = os.getenv('BACKEND_URL', '').strip()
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
            'sha': sha,
        }
    }
    started_res = post_json(build_url(backend_url, 'github-bot-started/'), started_body, '')
    eval_token = str(started_res.get('eval_token', '')).strip()
    if not eval_token:
        print('missing eval_token in github-bot-started response', file=sys.stderr)
        return 2

    tasks: Dict[str, Dict[str, Any]] = {}
    for folder in task_folders:
        print(f'Running task: {folder}')
        tasks[folder] = run_task(
            folder=folder,
            backend_url=backend_url,
            eval_token=eval_token,
            timeout_seconds=timeout_seconds,
        )

    finished_body = {
        'meta': {
            'repository': repository,
            'run_id': run_id,
            'sha': sha,
        },
        'tasks': tasks,
    }

    post_json(build_url(backend_url, 'github-bot-finished/'), finished_body, eval_token)
    print('Evaluation finished successfully.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
