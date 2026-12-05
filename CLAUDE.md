# AI Pipeline Sandbox

Small FastAPI notes API used as the target repo for the Jira -> GitHub AI pipeline.

## Setup and checks
- Install: `pip install -e ".[dev]"`
- Test: `pytest` (coverage must stay >= 80%)
- Lint/format: `ruff check . && ruff format --check .` (fix with `ruff check --fix . && ruff format .`)

## Conventions
- Endpoints live in `app/main.py` until a module grows past ~200 lines; then split into `app/<feature>.py` with an `APIRouter`.
- Every new endpoint gets tests in `tests/test_<feature>.py` using the `client` fixture.
- Use Pydantic models for request/response bodies.
- Do not edit `.github/`, `.ai-pipeline.yml`, or `pyproject.toml` unless the ticket explicitly asks for it.
