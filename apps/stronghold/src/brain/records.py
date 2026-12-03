"""A long-term memory record: one Markdown file with a small header.

    ---
    id: "<32 hex>"
    title: "Tea notes"
    tags: ["tea"]
    ...
    ---

    The body, as Markdown.

Each header value is JSON, so a title may hold any character and the header needs no YAML library.
A file with no header at all is a plain Markdown file the user dropped in; it is adopted as a manual record.
"""

from __future__ import annotations

import hashlib
import json
import ntpath
import re
from dataclasses import asdict, dataclass
from pathlib import PureWindowsPath

TITLE_MAX = 200
TAG_MAX = 30
MAX_TAGS = 10
SOURCES = ("manual", "automatic", "shared")
EDITORS = ("user", "agent")
MAX_DEPTH = 3
HISTORY_LIMIT = 10
NOTE_ITEMS = "\n\n<!-- ember:note-items -->\n"
_FENCE = "---"
_ID = re.compile(r"[0-9a-f]{32}")
_SEGMENT = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")

_TAG = re.compile(r"[a-z0-9][a-z0-9_-]*")


def normalize_tags(raw: list[str]) -> list[str]:
    """Trimmed, lowercase tags without repeats, in the order given. Raises ValueError
    for a tag that is empty, too long or has characters other than a-z, 0-9, - and _."""
    tags: list[str] = []
    for item in raw:
        tag = item.strip().lower()
        if not tag or len(tag) > TAG_MAX or not _TAG.fullmatch(tag):
            raise ValueError(f"A tag is 1 to {TAG_MAX} characters: letters, digits, - and _")
        if tag not in tags:
            tags.append(tag)
    if len(tags) > MAX_TAGS:
        raise ValueError(f"A note can have at most {MAX_TAGS} tags")
    return tags


class RecordError(ValueError):
    """A header or a folder is unusable; the message is safe to show (it never holds file text)."""


@dataclass(frozen=True)
class NoteVersion:
    revision: int
    updated_at: str
    title: str
    body: str
    tags: tuple[str, ...]


@dataclass(frozen=True)
class Record:
    id: str
    title: str
    body: str
    folder: str = ""
    tags: tuple[str, ...] = ()
    source: str = "manual"
    last_editor: str = "user"
    agent_editable: bool = False
    edited: bool = False
    revision: int = 1
    created_at: str = ""
    updated_at: str = ""
    shared_from: str = ""
    archived: bool = False
    history: tuple[NoteVersion, ...] = ()

    @property
    def board_tags(self) -> tuple[str, ...]:
        # Expose legacy organization in Notes without moving files.
        legacy = tuple(part[:TAG_MAX] for part in self.folder.split("/") if part)
        return tuple(dict.fromkeys((*self.tags, *legacy)))

    def snapshot(self) -> NoteVersion:
        return NoteVersion(self.revision, self.updated_at, self.title, self.body, self.tags)


def reserved_name(name: str) -> bool:
    """Use the Windows filename rules on every platform, including Python 3.12."""
    check = getattr(ntpath, "isreserved", None)
    return check(name) if check is not None else PureWindowsPath(name).is_reserved()


def clean_folder(raw: str) -> str:
    """Normalize up to three relative folder segments inside an account."""
    text = raw.strip()
    if text.startswith("/") and not text.endswith("/"):
        raise RecordError("A folder must be relative to the brain.")
    text = text.strip("/")
    if not text:
        return ""
    segments = text.split("/")
    if len(segments) > MAX_DEPTH or not all(
        _SEGMENT.fullmatch(part) and not reserved_name(part) for part in segments
    ):
        raise RecordError(f"A folder is up to {MAX_DEPTH} levels of lowercase letters, digits, - and _ (40 characters each).")
    return "/".join(segments)


def slug(title: str) -> str:
    words = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40].strip("-")
    return words or "note"


def path_id(relative_path: str) -> str:
    """The id of a file that has no header yet: stable for its path, so a first save keeps it."""
    return hashlib.sha256(relative_path.encode("utf-8")).hexdigest()[:32]


def render(record: Record) -> str:
    header = {
        "id": record.id, "title": record.title, "tags": list(record.tags), "source": record.source,
        "last_editor": record.last_editor, "agent_editable": record.agent_editable, "edited": record.edited,
        "revision": record.revision, "created_at": record.created_at, "updated_at": record.updated_at,
    }
    if record.shared_from:
        header["shared_from"] = record.shared_from
    if record.archived:
        header["archived"] = True
    if record.history:
        header["history"] = [asdict(version) for version in record.history]
    lines = [_FENCE, *(f"{key}: {json.dumps(value, ensure_ascii=False)}" for key, value in header.items()), _FENCE, "", record.body]
    return "\n".join(lines) + "\n"


def header_line(line: str) -> tuple[str, object]:
    key, separator, raw = line.partition(": ")
    if not separator or not key.isidentifier():
        raise RecordError("A header line is not `key: value`.")
    try:
        return key, json.loads(raw)
    except ValueError:
        raise RecordError("A header value is not JSON.") from None


def _history(raw: object, current_revision: int) -> tuple[NoteVersion, ...]:
    if not isinstance(raw, list) or len(raw) > HISTORY_LIMIT:
        raise RecordError("The note history is invalid.")
    history = []
    for entry in raw:
        if not isinstance(entry, dict):
            raise RecordError("A note version is invalid.")
        revision, updated_at = entry.get("revision"), entry.get("updated_at")
        title, body, tags = entry.get("title"), entry.get("body"), entry.get("tags")
        if (type(revision) is not int or not 0 < revision < current_revision
                or not all(isinstance(value, str) for value in (updated_at, title, body))
                or not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags)):
            raise RecordError("A note version is invalid.")
        history.append(NoteVersion(revision, updated_at, title, body, tuple(tags)))
        current_revision = revision
    return tuple(history)


def parse(text: str, *, folder: str, fallback_id: str, fallback_title: str, fallback_time: str) -> Record:
    text = text.replace("\r\n", "\n")
    if not text.startswith(_FENCE + "\n"):
        return Record(fallback_id, fallback_title[:TITLE_MAX] or "note", text, folder,
                      created_at=fallback_time, updated_at=fallback_time)
    head, closed, rest = text[len(_FENCE) + 1:].partition("\n" + _FENCE + "\n")
    if not closed:
        raise RecordError("The header is not closed.")
    values = dict(header_line(line) for line in head.split("\n") if line)
    body = rest[1:] if rest.startswith("\n") else rest
    body = body[:-1] if body.endswith("\n") else body

    def text_of(key: str, default: str = "") -> str:
        value = values.get(key, default)
        if not isinstance(value, str):
            raise RecordError(f"{key} must be text.")
        return value

    record_id = text_of("id")
    title = text_of("title").strip()
    if not _ID.fullmatch(record_id) or not title or len(title) > TITLE_MAX:
        raise RecordError("The header needs a valid id and title.")
    raw_tags = values.get("tags", [])
    if not isinstance(raw_tags, list) or not all(isinstance(tag, str) for tag in raw_tags):
        raise RecordError("tags must be a list of text.")
    try:
        tags = tuple(normalize_tags(raw_tags))
    except ValueError:
        raise RecordError("A tag is not valid.") from None
    source, editor = text_of("source", "manual"), text_of("last_editor", "user")
    if source not in SOURCES or editor not in EDITORS:
        raise RecordError("Unknown source or editor.")
    flags = {name: values.get(name, False) for name in ("agent_editable", "edited", "archived")}
    revision = values.get("revision", 1)
    if not all(isinstance(flag, bool) for flag in flags.values()) or isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
        raise RecordError("A flag or the revision is not valid.")
    shared_from = text_of("shared_from")
    if len(shared_from) > 80:
        raise RecordError("shared_from is too long.")
    return Record(record_id, title, body, folder, tags, source, editor, flags["agent_editable"], flags["edited"], revision,
                  text_of("created_at", fallback_time), text_of("updated_at", fallback_time), shared_from=shared_from,
                  archived=flags["archived"], history=_history(values.get("history", []), revision))
