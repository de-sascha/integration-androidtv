"""
Unit tests for streaming voice commands to the Android TV.

:copyright: (c) 2026 by de-sascha.
:license: MPL-2.0, see LICENSE for more details.
"""

import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from androidtvremote2 import ConnectionClosed
from ucapi import AssistantEventType, StatusCodes
from ucapi.voice_assistant import AudioConfiguration, Commands, SampleFormat

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import voice_command  # noqa: E402  pylint: disable=wrong-import-position


class FakeStream:
    """Voice stream which stops listening after a number of silent chunks."""

    def __init__(self, silent_chunks: int | None = None, error: Exception | None = None):
        """Create a stream."""
        self.chunks: list[bytes] = []
        self.ended = False
        self._silent_chunks = silent_chunks
        self._error = error

    def send_chunk(self, chunk: bytes) -> bool:
        """Record the chunk."""
        if self._error:
            raise self._error
        if self._silent_chunks is not None and not any(chunk):
            if self._silent_chunks == 0:
                return False
            self._silent_chunks -= 1
        self.chunks.append(chunk)
        return True

    def end(self) -> None:
        """End the stream."""
        self.ended = True


class FakeSession:
    """Voice session of the Remote."""

    def __init__(self, chunks: list[bytes], sent_before: list[int], stream: FakeStream):
        """Create a session which delivers the chunks."""
        self.session_id = 5
        self.entity_id = "voice_assistant.tv"
        self.key = ("ws", 5)
        self.config = AudioConfiguration(channels=1, sample_rate=8000, sample_format=SampleFormat.I16)
        self.send_event = AsyncMock()
        self._chunks = chunks
        self._sent_before = sent_before
        self._stream = stream

    async def __aiter__(self):
        """Deliver the chunks and record how many were already sent to the TV."""
        for chunk in self._chunks:
            self._sent_before.append(len(self._stream.chunks))
            yield chunk


class VoiceStreamTest(unittest.IsolatedAsyncioTestCase):
    """Tests of on_voice_stream."""

    async def _run(self, stream: FakeStream, for_app: bool) -> tuple[FakeSession, list[int], AsyncMock]:
        sent_before: list[int] = []
        session = FakeSession([b"\x01\x02", b"\x03\x04"], sent_before, stream)
        # pylint: disable=protected-access
        voice_command._voice_stream_sessions[session.key] = voice_command._AtvVoiceSession(stream, for_app)
        with patch("voice_command.asyncio.sleep", AsyncMock()) as sleep:
            await voice_command.on_voice_stream(session)
        self.assertTrue(stream.ended)
        self.assertNotIn(session.key, voice_command._voice_stream_sessions)
        return session, sent_before, sleep

    async def test_audio_is_streamed_while_speaking(self):
        """Each chunk is sent before the next one is awaited."""
        stream = FakeStream()
        session, sent_before, _ = await self._run(stream, for_app=False)
        self.assertEqual([0, 1], sent_before)
        self.assertEqual([b"\x01\x02", b"\x03\x04", voice_command.SEARCH_TAIL], stream.chunks)
        self.assertEqual(AssistantEventType.FINISHED, session.send_event.await_args.args[0].type)

    async def test_app_gets_silence_until_it_stops_listening(self):
        """The silence ends as soon as the TV closes the session."""
        stream = FakeStream(silent_chunks=4)
        _, _, sleep = await self._run(stream, for_app=True)
        self.assertEqual([bytes(1600)] * 4, stream.chunks[2:])
        self.assertEqual(4, sleep.await_count)

    async def test_silence_for_an_app_is_limited(self):
        """An app which never stops listening doesn't keep the session open."""
        stream = FakeStream()
        await self._run(stream, for_app=True)
        self.assertEqual(30, len(stream.chunks[2:]))

    async def test_lost_connection_is_reported(self):
        """The Remote gets an error, not a finished event."""
        session, _, _ = await self._run(FakeStream(error=ConnectionClosed("lost")), for_app=True)
        self.assertEqual([AssistantEventType.ERROR], [call.args[0].type for call in session.send_event.await_args_list])


class VoiceStartTest(unittest.IsolatedAsyncioTestCase):
    """Tests of the voice_start command."""

    async def test_session_for_app_is_marked(self):
        """The session remembers whether an app requested it."""
        for for_app in (True, False):
            device = MagicMock(is_on=True, has_voice_request=for_app)
            device.start_voice = AsyncMock(return_value=FakeStream())
            entity = voice_command.VoiceCommand.__new__(voice_command.VoiceCommand)
            entity.id = "voice_assistant.tv"
            entity._device = device  # pylint: disable=protected-access
            entity._api = MagicMock(send_assistant_event=AsyncMock())  # pylint: disable=protected-access
            await entity._start_voice("ws", 7)  # pylint: disable=protected-access
            # pylint: disable=protected-access
            self.assertEqual(for_app, voice_command._voice_stream_sessions.pop(("ws", 7)).for_app)
            event = entity._api.send_assistant_event.await_args.args[1]
            self.assertEqual(AssistantEventType.READY, event.type)
        self.assertEqual(StatusCodes.BAD_REQUEST, await entity.command(Commands.VOICE_START, {}, websocket="ws"))


if __name__ == "__main__":
    unittest.main()
