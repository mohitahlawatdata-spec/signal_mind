"""Run the API: python -m signalmind.api"""

import uvicorn

from signalmind.alerts import configure_alerts
from signalmind.api import create_app
from signalmind.logs import configure_logging
from signalmind.settings import get_settings


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    configure_alerts(settings)
    uvicorn.run(
        create_app(settings),
        host=settings.api_host,
        port=settings.api_port,
        log_config=None,  # Keep our JSON logs.
        access_log=False,  # log_request does this without query strings.
    )


if __name__ == "__main__":
    main()
