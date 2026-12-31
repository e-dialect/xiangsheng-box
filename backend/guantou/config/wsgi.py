"""
WSGI config for config project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/3.0/howto/deployment/wsgi/
"""

import logging
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

application = get_wsgi_application()

# Optional per-worker initialization, after Django setup. Management commands
# and workers without an explicit station keep the lazy path.
if warmup := os.environ.get("BOX_SEARCH_WARMUP", "").strip():
    from django.db import connections
    from guantou.search_profiles.catalog import warm_station

    try:
        if not warm_station(warmup):
            logging.getLogger(__name__).warning(
                "Search warmup skipped, using lazy lookup"
            )
    except Exception:
        # A missing station or a database still migrating cannot take down WSGI.
        logging.getLogger(__name__).warning("Search warmup failed, using lazy lookup")
    finally:
        connections.close_all()
