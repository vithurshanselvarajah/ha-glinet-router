# The router accepts one command at a time.
PARALLEL_UPDATES = 1

from .entities.select import async_setup_entry as async_setup_entry  # noqa: E402
