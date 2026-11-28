"""Speech for agents: Bard over the connection Stronghold holds, as the signed-in account.

Stronghold records which Bard address made each clip, so Ember can play the audio these tools create.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from src.mcp_tools.scope import Account
from src.platform import PortcullisClient
from src.tool_services.client import ToolServices


class SpeechTools:
    def __init__(self, connections: ToolServices, platform: PortcullisClient) -> None:
        self._connections = connections
        self._platform = platform

    async def speak(self, account: Account, text: str, voice: str | None) -> dict[str, Any]:
        """One spoken clip. The log never holds the text."""
        try:
            made = await self._connections.call("POST", "/connections/bard/speak", {"text": text, "voice": voice})
        except HTTPException as error:
            return {"ok": False, "message": str(error.detail)}
        file_id = made.get("file_id")
        if not isinstance(file_id, str):
            return {"ok": False, "message": "Bard sent no audio."}
        await self._platform.log_action(account.uid, "bard.speak", f"Generated speech file {file_id}")
        return {"ok": True, "file_id": file_id, "voice": made.get("voice"), "duration_s": made.get("duration_s"),
                "message": "Speech ready. The player is shown in the chat."}

    async def voices(self, account: Account) -> dict[str, Any]:
        """The installed voices; `account` is verified by the caller and Bard is asked as that account."""
        try:
            found = await self._connections.call("GET", "/connections/bard/voices")
        except HTTPException as error:
            return {"ok": False, "message": str(error.detail)}
        voices = found.get("voices")
        if not isinstance(voices, list):
            return {"ok": False, "message": "Bard sent no voice list."}
        return {"ok": True, "voices": voices, "message": f"{len(voices)} voice(s) installed."}
