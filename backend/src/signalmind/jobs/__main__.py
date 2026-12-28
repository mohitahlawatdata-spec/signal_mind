"""Run the worker: python -m signalmind.jobs"""

import asyncio

from signalmind.jobs import create_jobs_app
from signalmind.logs import configure_logging
from signalmind.settings import get_settings
from signalmind.tracing import configure_tracing


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    configure_tracing("signalmind-worker", settings.otel_exporter_otlp_endpoint)
    app = create_jobs_app(settings.database_url)
    async with app.open_async():
        await app.run_worker_async()


if __name__ == "__main__":
    asyncio.run(main())
