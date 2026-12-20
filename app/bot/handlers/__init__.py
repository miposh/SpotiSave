from .commands import commands_router
from .spotify import spotify_router

__all__ = ["routers"]

routers = [
    commands_router,
    spotify_router,
]
