"""
Optional authentication, per Plan.txt: "Add authentication if the
application will be exposed beyond a trusted local demo."

Off by default -- a local demo on your own machine doesn't need it, and
forcing it on by default would just get in the way of running the API
locally. Set API_AUTH_ENABLED=true and API_KEY=<some secret> as
environment variables to turn it on before exposing this beyond your own
machine (e.g. deploying it somewhere reachable over a network).
"""

import os

from fastapi import Header, HTTPException, status

API_AUTH_ENABLED = os.environ.get("API_AUTH_ENABLED", "false").lower() == "true"
API_KEY = os.environ.get("API_KEY", "")


async def require_api_key(x_api_key: str = Header(default=None)):
    """FastAPI dependency. A no-op unless API_AUTH_ENABLED=true -- see
    module docstring. When enabled, every protected route needs a header
    X-API-Key: <API_KEY>."""
    if not API_AUTH_ENABLED:
        return
    if not API_KEY:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="API_AUTH_ENABLED is true but API_KEY is not set on the server.",
        )
    if x_api_key != API_KEY:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or missing API key")
