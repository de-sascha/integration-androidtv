"""The home screen must replace the picture of the previous app on the remote."""

import asyncio
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from ucapi.media_player import Attributes as MediaAttr  # noqa: E402

import tv  # noqa: E402

HOME = "com.google.android.apps.tv.launcherx"
APP = "de.swr.avp.ard.tv"


def _android_tv() -> tv.AndroidTv:
    """Create an instance like after a normal start: it gets connected, but init() is never called."""
    device_config = SimpleNamespace(
        use_external_metadata=True, use_chromecast=True, name="Test", id="test", address="127.0.0.1"
    )
    with patch.object(tv, "AndroidTVRemote"):
        return tv.AndroidTv("cert.pem", "key.pem", device_config, profile=None, loop=asyncio.get_running_loop())


class HomescreenImageTest(unittest.IsolatedAsyncioTestCase):
    """Tests for the image shown on the home screen."""

    async def test_home_screen_sends_its_image(self):
        """None would mean "no update": the remote would keep the logo of the previous app."""
        with patch.object(tv, "encode_icon_to_data_uri", AsyncMock(return_value="data:home")):
            update = await _android_tv()._apply_current_app_metadata(HOME)
        self.assertEqual("data:home", update[MediaAttr.MEDIA_IMAGE_URL])

    async def test_missing_image_clears_the_previous_one(self):
        """An empty string removes the picture on the remote."""
        with patch.object(tv, "encode_icon_to_data_uri", AsyncMock(return_value="")):
            update = await _android_tv()._apply_current_app_metadata(HOME)
        self.assertEqual("", update[MediaAttr.MEDIA_IMAGE_URL])

    async def test_home_screen_forgets_the_app_logo(self):
        """A late Google Cast status must not bring the logo of the previous app back."""
        atv = _android_tv()
        metadata = {"name": "ARD Mediathek", "icon": "data:ard"}
        with (
            patch.object(tv, "encode_icon_to_data_uri", AsyncMock(return_value="data:home")),
            patch.object(tv, "get_app_metadata", AsyncMock(return_value=metadata)),
        ):
            update = await atv._apply_current_app_metadata(APP)
            self.assertEqual("data:ard", update[MediaAttr.MEDIA_IMAGE_URL])
            await atv._apply_current_app_metadata(HOME)
        self.assertEqual("", atv._app_image_url)


if __name__ == "__main__":
    unittest.main()
