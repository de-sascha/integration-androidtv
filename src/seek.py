"""
Seeking with a slider: wait until a position is chosen before seeking.

While a finger is on the touch slider, the Remote sends the chosen position every 0.2 seconds as long as it differs from
the position the integration reports. Seeking to each of them makes the picture jump until the finger is lifted.

An integration isn't told when the finger is lifted. But if the reported position is always slightly off, the Remote
keeps on sending while the finger rests, and silence means that it was lifted.

:copyright: (c) 2026 by de-sascha.
:license: MPL-2.0, see LICENSE for more details.
"""

import asyncio
from typing import Awaitable, Callable

SEEK_DELAY: float = 2.0
"""Seconds after lifting the finger before seeking. Touching the slider again in the meantime continues choosing."""

UNMOVED_TOLERANCE: int = 3
"""The Remote also sends the current position if a finger rests on the slider without moving. That's not a choice."""


def position_while_choosing(position: int, duration: int) -> int:
    """
    Return the position to report while choosing: next to the chosen one, for the Remote to keep on sending.

    The Remote counts up while playing. Reporting a later position avoids that it catches up with the chosen one. At the
    end, where there is no later position, it has to be a few seconds earlier.
    """
    return position + 1 if position < duration else max(0, position - 3)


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
        self._moved = False

    @property
    def active(self) -> bool:
        """Return true from the first position until the device has been told to seek."""
        return self._task is not None and not self._task.done()

    def request(self, position: int, current: float) -> bool:
        """
        Choose a position. Has to be called for every command of the Remote, also if it repeats the last one.

        :param position: chosen position in seconds.
        :param current: current media position in seconds.
        :return: True if a position other than the current one is chosen.
        """
        if self.active:
            self._moved = self._moved or position != self._target
        else:
            self._moved = abs(position - current) > UNMOVED_TOLERANCE

        self._stop()
        self._target = position
        self._task = self._create_task(self._seek_after_delay(position))
        return self._moved

    def cancel(self) -> None:
        """Forget the chosen position, for example because other media is playing."""
        self._stop()
        self._target = None
        self._moved = False

    def _stop(self) -> None:
        if self._task:
            self._task.cancel()
        self._task = None

    async def _seek_after_delay(self, position: int) -> None:
        await asyncio.sleep(SEEK_DELAY)
        if self._moved:
            await self._seek(position)
