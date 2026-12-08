"""One import per service module (each module calls services.register on import)."""
from . import matrix  # noqa: F401 - AniMe Matrix / Slash control
