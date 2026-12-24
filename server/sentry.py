import json
import re

import sentry_sdk
from sentry_sdk.integrations.logging import LoggingIntegration

PHONE_RE = re.compile(r"992\d{9}")

# Error reports go to an outside service, so send only the error itself.
DATA_COLLECTION = {
    "user_info": False,
    "cookies": {"mode": "off"},
    "http_headers": {"request": {"mode": "off"}},
    "http_bodies": [],
    "url_query_params": {"mode": "off"},
    "database_query_data": False,
    "queues": False,
    "stack_frame_variables": False,
}


def hide_phones(event, hint):
    # A phone can still be in the error text, for example in a database error.
    return json.loads(PHONE_RE.sub("992*********", json.dumps(event, default=str)))


def setup_sentry(dsn, environment, **options):
    sentry_sdk.init(
        dsn=dsn,
        environment=environment,
        data_collection=DATA_COLLECTION,
        before_send=hide_phones,
        # Logs contain phones and login codes.
        integrations=[LoggingIntegration(level=None, breadcrumb_level=None)],
        **options,
    )
