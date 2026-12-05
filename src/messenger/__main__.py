"""python -m messenger → start the server with HOST / PORT from .env."""

import uvicorn

from .config import Settings

if __name__ == "__main__":
    s = Settings.from_env()
    uvicorn.run("messenger.server:app", host=s.host, port=s.port)
