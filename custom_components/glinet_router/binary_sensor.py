# The coordinator fetches all data, so entity updates need no limit.
PARALLEL_UPDATES = 0

from .entities.binary_sensor import async_setup_entry as async_setup_entry  # noqa: E402
