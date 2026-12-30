"""The displayed position must follow a jump which was not made with the media player of this integration."""

import asyncio
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from ucapi.media_player import Attributes as MediaAttr  # noqa: E402

import tv  # noqa: E402


def _status(current_time: float, player_state: str = "PLAYING"):
    """Create a Google Cast media status."""
    return SimpleNamespace(
        player_state=player_state,
        album_name=None,
        artist=None,
        title="Sermon",
        current_time=current_time,
        playback_rate=1 if player_state == "PLAYING" else 0,
        duration=1693,
        metadata_type=None,
        images=[],
    )


class MediaPositionTest(unittest.IsolatedAsyncioTestCase):
    """Positions sent to the remote for a sequence of Google Cast media status."""

    async def asyncSetUp(self):
        """Create a device which records the sent positions."""
        self._now = time.time()
        clock = patch.object(tv.time, "time", lambda: self._now)
        clock.start()
        self.addCleanup(clock.stop)
        config = SimpleNamespace(
            use_external_metadata=False, use_chromecast=True, name="Test", id="test", address="127.0.0.1"
        )
        with patch.object(tv, "AndroidTVRemote"):
            self._tv = tv.AndroidTv("cert.pem", "key.pem", config, profile=None, loop=asyncio.get_running_loop())
        self._positions = []
        self._tv.events.on(tv.Events.UPDATE, self._on_update)

    def _on_update(self, _identifier, update):
        if MediaAttr.MEDIA_POSITION in update:
            self._positions.append(update[MediaAttr.MEDIA_POSITION])

    async def _status_after(self, seconds: float, current_time: float, player_state: str = "PLAYING"):
        self._now += seconds
        await self._tv._handle_new_media_status(_status(current_time, player_state))
        await asyncio.sleep(0)

    async def test_jump_shortly_after_an_update(self):
        """Seen on December 25, 2026: jump to 1104 s, six seconds later back to the start."""
        await self._status_after(0, 7)
        await self._status_after(62, 1104)
        await self._status_after(6, 0)
        self.assertEqual([7, 1104, 0], self._positions)

    async def test_forward_jump_shortly_after_an_update(self):
        """The same in the other direction."""
        await self._status_after(0, 7)
        await self._status_after(10, 600)
        self.assertEqual([7, 600], self._positions)

    async def test_normal_playback_is_not_reported_all_the_time(self):
        """The remote counts up itself, an update every 30 seconds is enough."""
        await self._status_after(0, 7)
        for second in range(1, 30):
            await self._status_after(1, 7 + second + (second % 3 - 1))
        self.assertEqual([7], self._positions)
        await self._status_after(2, 38)
        self.assertEqual([7, 38], self._positions)

    async def test_jump_while_paused(self):
        """While paused nothing counts up, so the position itself is compared."""
        await self._status_after(0, 100, "PAUSED")
        await self._status_after(20, 100, "PAUSED")
        self.assertEqual([100], self._positions)
        await self._status_after(1, 0, "PAUSED")
        self.assertEqual([100, 0], self._positions)

    async def test_no_update_while_choosing(self):
        """A position being chosen on the touch slider must not be overwritten."""
        await self._status_after(0, 7)
        with patch.object(type(self._tv._seek_buffer), "active", True):
            await self._status_after(5, 900)
        self.assertEqual([7], self._positions)


if __name__ == "__main__":
    unittest.main()
