#!/usr/bin/env bash
set -euo pipefail

echo "==> Waiting for PostgreSQL..."
python - <<'PY'
import asyncio, os, sys, time

url = os.environ.get("DATABASE_URL", "")
if not url:
    print("DATABASE_URL is required", file=sys.stderr)
    sys.exit(1)

async def wait_db(timeout_sec: float = 60.0) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy import text

    engine = create_async_engine(url, pool_pre_ping=True)
    deadline = time.monotonic() + timeout_sec
    last = None
    while time.monotonic() < deadline:
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            await engine.dispose()
            print("PostgreSQL is ready.")
            return
        except Exception as exc:  # noqa: BLE001
            last = exc
            await asyncio.sleep(1.5)
    await engine.dispose()
    raise SystemExit(f"PostgreSQL not ready: {last}")

asyncio.run(wait_db())
PY

echo "==> Running Alembic migrations..."
alembic upgrade head

echo "==> Starting API..."
exec "$@"
