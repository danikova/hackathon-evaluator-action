# Hackathon Evaluator Action

Reusable GitHub Action for running task folders (`*/main.py`) and reporting results to backend endpoints.

For each task, the action now:

1. Fetches active input cases from backend `run_task_inputs`.
2. Falls back to local `input.txt` only when backend has no cases (or fetch fails).
3. Executes the task for all cases.
4. Aggregates an `average_score` (`passed_cases / total_cases`) and posts it back in task output payload.

## Inputs

- `backend_url` (required): Base API URL (example: `https://host/custom_api/`)
- `timeout_seconds` (default: `5`): Per-task timeout
- `python_version` (default: `3.11`)
- `install_requirements` (default: `true`)

## Usage

```yaml
name: Evaluate
on:
  push:
    branches: [main]

jobs:
  evaluate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: danikova/hackathon-evaluator-action@main
        with:
          backend_url: ${{ secrets.HACKATHON_SERVER }}
          timeout_seconds: '5'
```
