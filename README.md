# Hackathon Evaluator Action

Reusable GitHub Action for running task folders (`*/main.py`) and reporting results to backend endpoints.

## Inputs

- `backend_url` (required): Base API URL (example: `https://host/custom_api/`)
- `backend_token` (optional): Sent as `Authorization: Bearer <token>`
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
          backend_token: ${{ secrets.HACKATHON_SERVER_TOKEN }}
          timeout_seconds: '5'
```
