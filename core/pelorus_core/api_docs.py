"""The interactive API pages (``/docs``, ``/redoc``, ``/openapi.json``) list every route to anyone on the
network, so they are off. ``PELORUS_API_DOCS=true`` turns them on for development."""

import os


def api_docs_off() -> dict[str, None]:
    if os.environ.get("PELORUS_API_DOCS", "").lower() == "true":
        return {}
    return {"docs_url": None, "redoc_url": None, "openapi_url": None}
