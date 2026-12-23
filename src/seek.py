"""
Seeking with a slider: wait until a position is chosen before seeking.

While a finger is on the touch slider, the Remote sends the chosen position up to five times a second.
Seeking to each of them makes the picture jump until the finger is lifted.

:copyright: (c) 2026 by de-sascha.
:license: MPL-2.0, see LICENSE for more details.
"""

import asyncio
import time
from typing import Awaitable, Callable

SEEK_DELAY: float = 1.0
"""Seconds without a new position after which it counts as chosen."""

SEEK_REPEAT_WINDOW: float = 2.0
"""A repeated position within this time belongs to a finger which is still resting on the slider."""


class SeekBuffer:
    """Collects seek positions and seeks once to the last one."""

    def __init__(self, seek: Callable[[int], Awaitable[None]], create_task: Callable[..., asyncio.Task]):
        """
        Create a buffer.

        :param seek: seeks to the given position in seconds.
        :param create_task: starts and tracks a background task.
        """
        self._seek = seek
        self._create_task = create_task
        self._task: asyncio.Task | None = None
        self._target: int | None = None
        self._last_request: float = 0

    @property
    def active(self) -> bool:
        """Return true from the first position until the device has been told to seek."""
        return self._task is not None and not self._task.done()

    def request(self, position: int) -> bool:
        """
        Choose a position.

        :return: False if it repeats the last one, which neither prolongs the delay nor seeks again.
        """
        now = time.monotonic()
        repeated = position == self._target and now - self._last_request < SEEK_REPEAT_WINDOW
        self._last_request = now
        if repeated:
            return False

        self.cancel()
        self._target = position
        self._task = self._create_task(self._seek_after_delay(position))
        return True

    def cancel(self) -> None:
        """Forget the chosen position, for example because other media is playing."""
        if self._task:
            self._task.cancel()
        self._task = None
        self._target = None

    async def _seek_after_delay(self, position: int) -> None:
        await asyncio.sleep(SEEK_DELAY)
        await self._seek(position)
