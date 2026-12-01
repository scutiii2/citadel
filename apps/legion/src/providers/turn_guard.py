"""Shared per-turn budgets and repeated-call detection for tool loops."""

from __future__ import annotations

import json
from contextlib import AbstractAsyncContextManager
from typing import Any

from src.citadel_auth.failure import parse
from src.providers import deadlines


class TurnStopped(Exception):
    """A guard ended the turn with an explanation safe to show the user."""

    def __init__(self, message: str, reason: str = "turn guard") -> None:
        super().__init__(message)
        self.reason = reason


class LimitAnswer:
    """Shared instructions and notices for a limit-forced answer."""

    def __init__(self, reason: str) -> None:
        self.reason = reason

    @property
    def instruction(self) -> str:
        return (f"The {self.reason} has been reached. Answer only from the tool results already "
                "provided, and say what information is missing. Do not call tools.")

    @property
    def skipped(self) -> str:
        return f"Not run because the {self.reason} was reached."

    def answer(self, text: str) -> str:
        return f"{text}\n\nNote: The {self.reason} was reached; this answer may be incomplete."


class TurnGuard:
    """Bound elapsed time, weighted tokens, and identical calls within one turn.

    Count cache-read input tokens at one tenth for the budget only. Usage
    arrives at round boundaries, so the cap may overshoot by one response.
    Check before running tools or retrying, not before returning a final answer.
    Timeouts interrupt async waits; synchronous tools already running on a
    worker cannot be forcibly undone.
    """

    def __init__(self, max_tokens: int = 100_000, max_seconds: float = 300) -> None:
        self.max_tokens = max_tokens
        self.max_seconds = max_seconds
        self._last_call: str | None = None
        self._repetitions = 0
        self._failures: dict[str, str] = {}

    def timeout(self) -> AbstractAsyncContextManager[deadlines.Deadline]:
        """Apply the turn deadline to the entire provider loop. Waiting on a server's question does not count."""
        return deadlines.deadline(self.max_seconds)

    def check_tokens(self, total: int | None, cached: int = 0) -> None:
        # Compare in tenths of a token so the boundary is exact.
        if total is not None and 10 * total - 9 * cached >= 10 * self.max_tokens:
            raise TurnStopped(f"Stopped: this turn reached its token budget ({self.max_tokens:,} tokens).", "token budget")

    @staticmethod
    def _call_key(name: str, arguments: Any) -> str:
        return json.dumps([name, arguments], sort_keys=True, separators=(",", ":"))

    def note_result(self, name: str, arguments: Any, text: str) -> None:
        failure = parse(text)
        if failure is None:
            return
        key = self._call_key(name, arguments)
        if failure.retryable is False:
            self._failures[key] = failure.text
        elif key == self._last_call:
            self._last_call = None

    def check_call(self, name: str, arguments: Any, *, polling: bool = False) -> None:
        key = self._call_key(name, arguments)
        if key in self._failures:
            raise TurnStopped(self._failures[key], "non-retryable tool failure")
        self._repetitions = self._repetitions + 1 if key == self._last_call else 1
        self._last_call = key
        if self._repetitions >= 3 and not polling:
            raise TurnStopped(f"Stopped: tool '{name}' repeated the same arguments three times without progress.", "repeated tool call")

    def time_message(self) -> str:
        return f"Stopped: this turn reached its time budget ({self.max_seconds:g} seconds)."
