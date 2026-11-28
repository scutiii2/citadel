from fastapi import HTTPException

from src.mcp_tools.scope import Account
from src.mcp_tools.speech_tools import SpeechTools

ANA = Account("u-1", "ana", "ana@example.com")


class Connections:
    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.calls = reply, error, []

    async def call(self, method, path, body=None):
        self.calls.append((method, path, body))
        if self.error:
            raise self.error
        return self.reply


class Platform:
    def __init__(self):
        self.lines = []

    async def log_action(self, uid, action, message):
        self.lines.append((uid, action, message))


async def test_speech_returns_the_clip_and_logs_no_text():
    connections, platform = Connections({"file_id": "a" * 32, "voice": "amy", "duration_s": 1.5}), Platform()
    answer = await SpeechTools(connections, platform).speak(ANA, "private words", None)
    assert answer["ok"] is True and answer["file_id"] == "a" * 32 and answer["voice"] == "amy"
    assert connections.calls == [("POST", "/connections/bard/speak", {"text": "private words", "voice": None})]
    assert platform.lines[0][:2] == ("u-1", "bard.speak") and "private words" not in platform.lines[0][2]


async def test_the_voice_list_comes_from_bard():
    answer = await SpeechTools(Connections({"voices": ["amy"], "models": {}}), Platform()).voices(ANA)
    assert answer["ok"] is True and answer["voices"] == ["amy"]


async def test_a_bard_failure_is_a_result_with_its_reason():
    tools = SpeechTools(Connections(error=HTTPException(502, "[1002] Bard is unreachable. Try again.")), Platform())
    for answer in (await tools.speak(ANA, "hi", None), await tools.voices(ANA)):
        assert answer == {"ok": False, "message": "[1002] Bard is unreachable. Try again."}


async def test_a_reply_without_audio_is_refused():
    answer = await SpeechTools(Connections({}), Platform()).speak(ANA, "hi", None)
    assert answer["ok"] is False
