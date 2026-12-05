# ai-pipeline-sandbox

Sandbox app for the Jira -> GitHub AI pipeline. Tickets in Jira become PRs here; a human merges.

```bash
pip install -e ".[dev]"
pytest
uvicorn app.main:app --reload   # optional, needs `pip install uvicorn`
```
