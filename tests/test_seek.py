"""
Unit tests for seeking with the touch slider.

:copyright: (c) 2026 by de-sascha.
:license: MPL-2.0, see LICENSE for more details.
"""

import asyncio
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from ucapi import StatusCodes
from ucapi.media_player import Attributes

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import seek  # noqa: E402  pylint: disable=wrong-import-position
import tv  # noqa: E402  pylint: disable=wrong-import-position


def media_status(current_time: float, title: str = "News", duration: float = 934):
    """Create a Google Cast media status."""
    return SimpleNamespace(
        player_state="PLAYING",
        album_name=None,
        artist=None,
        title=title,
        current_time=current_time,
        playback_rate=1,
        duration=duration,
        metadata_type=None,
        images=[],
    )


class SeekTest(unittest.IsolatedAsyncioTestCase):
    """Seek commands of the Remote, with shortened delays."""

    async def asyncSetUp(self):
        """Create a device with a fake Google Cast connection."""
        patcher = patch.object(seek, "SEEK_DELAY", 0.1)
        patcher.start()
        self.addCleanup(patcher.stop)
        config = MagicMock(address="127.0.0.1", id="tv", use_chromecast=True, use_external_metadata=False)
        config.name = "TV"
        with patch.object(tv, "AndroidTVRemote"):
            self.tv = tv.AndroidTv("cert", "key", config)
        self.cast_seek = MagicMock()
        self.tv._chromecast = MagicMock()
        self.tv._chromecast.media_controller.seek = self.cast_seek
        await self.tv._handle_new_media_status(media_status(0))
        self.positions = []
        self.tv.events.on(tv.Events.UPDATE, self._update)

    def _update(self, _identifier, update):
        if Attributes.MEDIA_POSITION in update:
            self.positions.append(update[Attributes.MEDIA_POSITION])

    def _seeks(self) -> list[int]:
        return [call.args[0] for call in self.cast_seek.call_args_list]

    async def _swipe(self, positions, interval=0.02):
        for position in positions:
            self.assertEqual(StatusCodes.OK, await self.tv.media_seek(position))
            await asyncio.sleep(interval)

    async def test_swipe_seeks_once_to_the_last_position(self):
        """Positions recorded on a Remote 3."""
        await self._swipe([92, 187, 371, 492, 536, 540, 540, 540])
        self.assertEqual([], self._seeks())
        await asyncio.sleep(0.2)
        self.assertEqual([540], self._seeks())

    async def test_position_is_reported_right_away(self):
        """The next swipe has to start at the chosen position. One second off: the Remote keeps on sending."""
        await self._swipe([300])
        self.assertEqual([301], self.positions)
        self.assertEqual(301, self.tv.attributes[Attributes.MEDIA_POSITION])
        await asyncio.sleep(0.2)
        self.assertEqual([301, 300], self.positions)

    async def test_position_at_the_end(self):
        """There is no later position than the end."""
        await self._swipe([934])
        self.assertEqual([931], self.positions)

    async def test_old_position_is_ignored_while_choosing(self):
        """A media status between choosing and seeking has the old position."""
        await self._swipe([300])
        self.tv._last_update_position_time = 0
        await self.tv._handle_new_media_status(media_status(12))
        self.assertEqual([301], self.positions)

    async def test_resting_finger_does_not_seek(self):
        """The Remote repeats the position until the finger is lifted."""
        await self._swipe([300] * 12, interval=0.05)
        self.assertEqual([], self._seeks())
        self.assertEqual([301], self.positions)
        await asyncio.sleep(0.2)
        self.assertEqual([300], self._seeks())

    async def test_touch_without_moving(self):
        """The Remote sends the current position when it has counted up."""
        await self._swipe([0, 0, 0])
        await asyncio.sleep(0.2)
        self.assertEqual([], self._seeks())
        self.assertEqual([], self.positions)

    async def test_lifting_the_finger_shortly(self):
        """Touching the slider again continues choosing."""
        await self._swipe([100, 200])
        await asyncio.sleep(0.05)
        await self._swipe([201, 250])
        await asyncio.sleep(0.2)
        self.assertEqual([250], self._seeks())

    async def test_jittering_finger_does_not_seek_continuously(self):
        """A finger trembling on the slider never chooses a position."""
        await self._swipe([300, 303, 300, 297] * 5)
        self.assertEqual([], self._seeks())
        await asyncio.sleep(0.2)
        self.assertEqual([297], self._seeks())

    async def test_two_swipes(self):
        """Every swipe seeks."""
        for positions in ([100, 200], [250, 300]):
            await self._swipe(positions)
            await asyncio.sleep(0.2)
        self.assertEqual([200, 300], self._seeks())

    async def test_next_media_cancels(self):
        """A position chosen for the previous media is dropped."""
        await self._swipe([300])
        await self.tv._handle_new_media_status(media_status(0, title="Weather", duration=60))
        await asyncio.sleep(0.2)
        self.assertEqual([], self._seeks())

    async def test_failure_restores_the_real_position(self):
        """The next media status corrects the position if seeking failed."""
        self.cast_seek.side_effect = RuntimeError("no session")
        await self._swipe([300])
        await asyncio.sleep(0.2)
        await self.tv._handle_new_media_status(media_status(12))
        self.assertEqual([301, 12], self.positions)

    async def test_without_google_cast(self):
        """Seeking needs Google Cast."""
        self.tv._chromecast = None
        self.assertEqual(StatusCodes.SERVICE_UNAVAILABLE, await self.tv.media_seek(5))


if __name__ == "__main__":
    unittest.main()
