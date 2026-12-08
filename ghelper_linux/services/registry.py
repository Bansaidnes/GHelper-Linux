"""One import per service module (each module calls services.register on import)."""
from . import lighting  # noqa: F401
