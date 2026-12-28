"""Run the worker: python -m signalmind.jobs"""

import asyncio

from signalmind.alerts import configure_alerts
from signalmind.jobs import create_jobs_app
from signalmind.logs import configure_logging
from signalmind.settings import get_settings


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    configure_alerts(settings)
    app = create_jobs_app(settings.database_url)
    async with app.open_async():
        await app.run_worker_async()


if __name__ == "__main__":
    asyncio.run(main())
