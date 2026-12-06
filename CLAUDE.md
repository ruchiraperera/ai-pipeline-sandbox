# AI Pipeline Sandbox

Small FastAPI notes API used as the target repo for the Jira -> GitHub AI pipeline.

## Setup and checks
- Install: `pip install -e ".[dev]"`
- Test: `pytest` (coverage must stay >= 80%). Needs Chromium once: `python -m playwright install chromium`
- Screenshots locally: `EVIDENCE_DIR=/tmp/evidence pytest tests/e2e`
- Lint/format: `ruff check . && ruff format --check .` (fix with `ruff check --fix . && ruff format .`)

## Conventions
- Endpoints live in `app/main.py` until a module grows past ~200 lines; then split into `app/<feature>.py` with an `APIRouter`.
- Every new endpoint gets tests in `tests/test_<feature>.py` using the `client` fixture.
- Use Pydantic models for request/response bodies.
- End-to-end tests live in `tests/e2e/` (Playwright, see `tests/e2e/conftest.py`). For every
  acceptance criterion of a ticket, add an e2e test that demonstrates it and captures evidence:
  `evidence.page(page, "<criterion>")` for UI pages, `evidence.api(page, "<criterion>", ...)` for
  API calls. Use the criterion text exactly; the AI pipeline attaches the screenshots to the PR.
- Do not edit `.github/`, `.ai-pipeline.yml`, or `pyproject.toml` unless the ticket explicitly asks for it.
