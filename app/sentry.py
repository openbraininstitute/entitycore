"""Sentry integration."""

import logging

import sentry_sdk
from sentry_sdk.integrations.loguru import LoguruIntegration

from app.config import settings

_PII_TERMS = ["forwarded", "-ip", "remote-", "via", "-user"]


def init_sentry() -> None:
    """Initialize the Sentry SDK.

    Must be called after ``configure_logging``, which removes all the loguru handlers,
    including the ones registered by the Sentry loguru integration.

    The stdlib logs are forwarded to loguru by ``InterceptHandler``, so they are captured
    by the loguru integration: errors as events, and info or above as breadcrumbs.
    """
    sentry_sdk.init(
        dsn=settings.SENTRY_DSN,
        environment=settings.DEPLOYMENT_ENV,
        release=settings.APP_VERSION,
        traces_sample_rate=settings.SENTRY_TRACES_SAMPLE_RATE,
        profile_session_sample_rate=settings.SENTRY_PROFILE_SESSION_SAMPLE_RATE,
        profile_lifecycle="trace",
        # similar to send_default_pii=False in sentry-sdk 2.x, see the 3.x MIGRATION_GUIDE.md
        data_collection={
            "user_info": False,
            "http_bodies": [],
            "gen_ai": {"inputs": False, "outputs": False},
            "database_query_data": False,
            "http_headers": {"request": {"mode": "denylist", "terms": _PII_TERMS}},
            "cookies": {"mode": "denylist", "terms": _PII_TERMS},
            "url_query_params": {"mode": "denylist", "terms": _PII_TERMS},
            # local variables are collected, with the sensitive values filtered as in 2.x
            "stack_frame_variables": {"mode": "denylist"},
        },
        integrations=[
            LoguruIntegration(
                level=None,  # don't send the logs to Sentry Logs
                event_level=logging.ERROR,
                breadcrumb_level=logging.INFO,
            ),
        ],
    )
