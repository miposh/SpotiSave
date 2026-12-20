# Agent notes

## Environment

- Install dependencies: `uv sync`
- Runtime requires `BOT_TOKEN`, `POSTGRES_PASSWORD`, `REDIS_USERNAME`, and `REDIS_PASSWORD` in `.env` or the environment.
- Database migrations are applied automatically during `main.py` startup when pending revisions exist; manual fallback: `uv run alembic upgrade head`

## Verification

- Syntax check: `.venv/bin/python -m compileall -q app main.py`
- Lint changed Python files: `uv run ruff check app main.py`
- Stricter style/import check: `uv run ruff check --select E,F,I,W app main.py`
- Check migration chain without connecting to PostgreSQL: `uv run alembic heads`
