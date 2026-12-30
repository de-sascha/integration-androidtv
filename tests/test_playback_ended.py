"""
Tests for leaving a video with the back button: the app is still in front, but nothing is playing anymore.

Google Cast reports IDLE without any media information then, recorded from a Google TV Streamer with YouTube.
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

YOUTUBE = "com.google.android.youtube.tv"
ARD = "de.swr.avp.ard.tv"
HOME = "com.google.android.apps.tv.launcherx"


class PlaybackEndedTest(unittest.IsolatedAsyncioTestCase):
    """Collects what the Remote was told."""

    async def asyncSetUp(self):
        """Create a device without network connections, with a video playing in YouTube."""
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
        self.device._get_homescreen_image = AsyncMock(return_value="home image")
        self.sent = {Attributes.STATE: States.ON}
        self.device.events = SimpleNamespace(emit=self._emit)
        await self.app(YOUTUBE)
        await self.play()

    def _emit(self, _event, _identifier, update):
        entity = SimpleNamespace(attributes=self.sent)
        self.sent.update(AndroidTVMediaPlayer.filter_changed_attributes(entity, update))

    async def app(self, package: str):
        """Receive the app in front."""
        self.device._atv.current_app = package
        await self.device._handle_current_app_updated(package)

    async def cast(self, state: str, position: float = 0, **media):
        """Receive a media status."""
        status = {
            "player_state": state,
            "current_time": position,
            "playback_rate": 1,
            "duration": None,
            "title": None,
            "artist": None,
            "album_name": None,
            "metadata_type": None,
            "images": [],
        }
        await self.device._handle_new_media_status(SimpleNamespace(**(status | media)))

    async def play(self, state: str = "PLAYING", title: str = "Film"):
        """Receive the media status of a video."""
        images = [SimpleNamespace(url=f"http://127.0.0.1/{title}.jpg")]
        await self.cast(state, 100, duration=500, title=title, artist="Channel", album_name="Album", images=images)

    def assert_no_media(self, title: str = "YouTube"):
        """Nothing of the video is left."""
        self.assertEqual(States.ON, self.sent[Attributes.STATE])
        self.assertEqual(title, self.sent[Attributes.MEDIA_TITLE])
        self.assertEqual("home image", self.sent[Attributes.MEDIA_IMAGE_URL])
        self.assertEqual("", self.sent[Attributes.MEDIA_ARTIST])
        self.assertEqual("", self.sent[Attributes.MEDIA_ALBUM])
        self.assertEqual(0, self.sent[Attributes.MEDIA_POSITION])
        self.assertEqual(0, self.sent[Attributes.MEDIA_DURATION])

    async def test_video_is_shown(self):
        self.assertEqual(States.PLAYING, self.sent[Attributes.STATE])
        self.assertEqual("Film", self.sent[Attributes.MEDIA_TITLE])
        self.assertEqual(500, self.sent[Attributes.MEDIA_DURATION])

    async def test_leaving_a_video_removes_it(self):
        await self.cast("IDLE")
        self.assert_no_media()

    async def test_leaving_a_paused_video_removes_it(self):
        await self.play("PAUSED")
        await self.cast("IDLE")
        self.assert_no_media()

    async def test_same_app_reported_again_is_not_playing(self):
        await self.cast("IDLE")
        await self.app(YOUTUBE)
        self.assert_no_media()
        await self.device._handle_is_on_updated(True)
        self.assert_no_media()

    async def test_same_app_reported_again_keeps_the_video(self):
        await self.app(YOUTUBE)
        self.assertEqual(States.PLAYING, self.sent[Attributes.STATE])
        await self.play("PAUSED")
        await self.app(YOUTUBE)
        self.assertEqual(States.PAUSED, self.sent[Attributes.STATE])
        self.assertEqual("Film", self.sent[Attributes.MEDIA_TITLE])

    async def test_next_video_is_shown(self):
        await self.cast("IDLE")
        await self.play(title="Next")
        self.assertEqual(States.PLAYING, self.sent[Attributes.STATE])
        self.assertEqual("Next", self.sent[Attributes.MEDIA_TITLE])
        self.assertEqual("http://127.0.0.1/Next.jpg", self.sent[Attributes.MEDIA_IMAGE_URL])
        self.assertEqual(100, self.sent[Attributes.MEDIA_POSITION])
        self.assertEqual(500, self.sent[Attributes.MEDIA_DURATION])

    async def test_next_video_during_the_lookup_of_the_app(self):
        lookup = self.device._apply_current_app_metadata

        async def slow_lookup(package):
            update = await lookup(package)
            self.device._apply_current_app_metadata = lookup
            await self.play(title="Next")
            return update

        self.device._apply_current_app_metadata = slow_lookup
        await self.cast("IDLE")
        self.assertEqual(States.PLAYING, self.sent[Attributes.STATE])
        self.assertEqual("Next", self.sent[Attributes.MEDIA_TITLE])

    async def test_other_apps_are_playing_as_before(self):
        await self.cast("IDLE")
        await self.app(ARD)
        self.assertEqual(States.PLAYING, self.sent[Attributes.STATE])

    async def test_home_screen_after_a_video(self):
        await self.app(HOME)
        await self.cast("IDLE")
        self.assertEqual(States.ON, self.sent[Attributes.STATE])
        self.assertEqual("", self.sent[Attributes.MEDIA_TITLE])
        self.assertEqual(0, self.sent[Attributes.MEDIA_DURATION])


if __name__ == "__main__":
    unittest.main()
