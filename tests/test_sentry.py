import sentry_sdk

from app import sentry as test_module
from app.config import settings


def test_init_sentry():
    test_module.init_sentry()

    client = sentry_sdk.get_client()
    assert client.is_active()
    assert client.transport is None  # without a DSN nothing is sent
    assert client.options["environment"] == settings.DEPLOYMENT_ENV
    assert client.options["release"] == settings.APP_VERSION
    assert client.options["traces_sample_rate"] == settings.SENTRY_TRACES_SAMPLE_RATE
    assert (
        client.options["profile_session_sample_rate"] == settings.SENTRY_PROFILE_SESSION_SAMPLE_RATE
    )
    assert client.options["profile_lifecycle"] == "trace"
    assert "loguru" in client.integrations
    assert "logging" not in client.integrations
    data_collection = client.options["data_collection"]
    assert data_collection["user_info"] is False
    assert data_collection["http_bodies"]  # request bodies are sent as in 2.x
    assert data_collection["cookies"]["mode"] == "off"
    assert data_collection["database_query_data"] is False
    assert data_collection["stack_frame_variables"]["mode"] == "denylist"
