"""
Tests for the media position on the Remote: it counts up by itself, but only while the state is PLAYING.

The media status messages were recorded from a Google TV Streamer with YouTube.
"""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

# pylint: disable=wrong-import-position,import-error,protected-access
import tv  # noqa: E402
from media_player import AndroidTVMediaPlayer  # noqa: E402
from ucapi.media_player import Attributes, States  # noqa: E402

DURATION = 5041.461


class RemoteDisplay:
    """Counts like the user interface of the Remote."""

    def __init__(self):
        """Create instance."""
        self.state = States.ON
        self.position = 0
        self.since = 0.0

    def shown(self, now: float) -> int:
        """Return the position the Remote shows at the given time."""
        return self.position + (
            int(now - self.since) if self.state == States.PLAYING else 0
        )

    def update(self, now: float, attributes: dict) -> None:
        """Handle an entity change event."""
        self.position = attributes.get(Attributes.MEDIA_POSITION, self.shown(now))
        self.state = attributes.get(Attributes.STATE, self.state)
        self.since = now


class MediaPositionTest(unittest.IsolatedAsyncioTestCase):
    """Replays media status messages and compares the Remote with the TV."""

    async def asyncSetUp(self):
        """Create a device without network connections."""
        self.now = 1000.0
        self.enterContext(patch("tv.time.time", lambda: self.now))
        self.enterContext(patch("tv.AndroidTVRemote", MagicMock()))
        config = SimpleNamespace(
            id="test",
            name="test",
            address="127.0.0.1",
            use_chromecast=True,
            use_chromecast_volume=False,
            use_external_metadata=False,
        )
        self.device = tv.AndroidTv("", "", config, MagicMock())
        self.device._chromecast_connect = AsyncMock()
        self.device._atv.current_app = "com.google.android.youtube.tv"
        self.remote = RemoteDisplay()
        self.sent = {Attributes.STATE: States.ON, Attributes.MEDIA_POSITION: 0}
        self.device.events = SimpleNamespace(emit=self._emit)

    def _emit(self, _event, _identifier, update):
        entity = SimpleNamespace(attributes=self.sent)
        changed = AndroidTVMediaPlayer.filter_changed_attributes(entity, update)
        self.sent.update(changed)
        self.remote.update(self.now, changed)

    async def cast(
        self, state: str, position: float, rate: float, at: float | None = None
    ):
        """Receive a media status."""
        if at is not None:
            self.now = 1000.0 + at
        await self.device._handle_new_media_status(
            SimpleNamespace(
                player_state=state,
                current_time=position,
                playback_rate=rate,
                duration=DURATION,
                title="Film",
                artist=None,
                album_name=None,
                metadata_type=None,
                images=[],
            )
        )

    def assert_shown(self, position: int, after: float = 0):
        """Both show whole seconds, but don't switch at the same moment."""
        self.assertIn(position - self.remote.shown(self.now + after), (0, 1))

    async def test_remote_waits_while_the_app_loads(self):
        await self.cast("PLAYING", 603.0, 1, 0)
        # jump, 2 seconds to load
        await self.cast("PLAYING", 3081, 0, 10)
        self.assertEqual(States.BUFFERING, self.remote.state)
        self.assert_shown(3081, after=1.9)
        await self.cast("PLAYING", 3081.034, 1, 11.99)
        self.assertEqual(States.PLAYING, self.remote.state)
        await self.cast("PLAYING", 3081.315, 1, 12.5)
        self.assert_shown(3081)
        self.assert_shown(3091, after=9.9)

    async def test_difference_of_more_than_a_second_is_corrected(self):
        await self.cast("PLAYING", 100.0, 1, 0)
        await self.cast("PLAYING", 108.4, 1, 10)
        self.assert_shown(108)

    async def test_small_difference_is_not_reported(self):
        await self.cast("PLAYING", 100.0, 1, 0)
        self.device.events.emit = MagicMock()
        await self.cast("PLAYING", 109.6, 1, 10)
        self.device.events.emit.assert_not_called()

    async def test_jump_back_to_the_last_reported_position(self):
        await self.cast("PLAYING", 100.0, 1, 0)
        await self.cast("PLAYING", 100.0, 1, 60)
        self.assert_shown(100)

    async def test_pause_stands_still(self):
        await self.cast("PLAYING", 100.0, 1, 0)
        await self.cast("PAUSED", 107.3, 0, 7.3)
        self.assertEqual(States.PAUSED, self.remote.state)
        self.assert_shown(107, after=60)
        await self.cast("PLAYING", 107.3, 1, 67.3)
        self.assert_shown(117, after=10)

    async def test_waking_up_the_remote_keeps_playing(self):
        await self.cast("PLAYING", 100.0, 1, 0)
        self.now += 50
        await self.device._handle_is_on_updated(True)
        self.assertEqual(States.PLAYING, self.remote.state)
        self.assert_shown(150)
        self.assert_shown(160, after=10)

    async def test_waking_up_the_remote_while_paused(self):
        await self.cast("PAUSED", 100.0, 0, 0)
        self.now += 50
        await self.device._handle_is_on_updated(True)
        self.assertEqual(States.PAUSED, self.remote.state)
        self.assert_shown(100, after=10)

    async def test_nothing_playing_is_on(self):
        await self.device._handle_is_on_updated(True)
        self.assertEqual(States.ON, self.remote.state)

    async def test_home_screen_is_on(self):
        await self.cast("PLAYING", 100.0, 1, 0)
        self.device._atv.current_app = "com.google.android.apps.tv.launcherx"
        await self.device._handle_is_on_updated(True)
        self.assertEqual(States.ON, self.remote.state)

    async def test_playing_is_reported_again_after_off(self):
        await self.cast("PLAYING", 100.0, 1, 0)
        await self.device._handle_is_on_updated(False)
        self.assertEqual(States.OFF, self.remote.state)
        await self.device._handle_is_on_updated(True)
        self.assertEqual(States.ON, self.remote.state)
        await self.cast("PLAYING", 200.0, 1, 30)
        self.assertEqual(States.PLAYING, self.remote.state)
        self.assert_shown(200)


if __name__ == "__main__":
    unittest.main()
