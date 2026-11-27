# Keep chat files until the chat is removed

Date: 2026-11-27. Status: design approved in chat, spec under review. Nothing built.

## Why

A stored file lives one hour. Editing or retrying an older question, or asking a follow-up later, then fails: the data
tools answer "Table not found or expired" and images stop showing.

**Goal:** every file a chat uses stays until the last chat using it is removed. When an account's storage is full, new
files are refused; nothing is removed to make room.

## Rules

- A chat **holds** a file. A held file never expires.
- A chat takes a hold on every file id its saved messages mention: attachment lines, typed text, answer text and links,
  tool arguments and tool results. Results of the listing tools (`tool_files_list`, `tool_pdf_listFiles`,
  `tool_media_listFiles`, `tool_media_packages`) do not count, so asking for a file list does not pin every file. A file
  the answer itself then names is held.
- Holds are only added while a chat exists. Editing, retrying, clearing or compacting a chat removes no hold.
- A branched chat holds the files its copied messages mention.
- Removing a chat (one chat, all chats, a folder with its chats, or an account's data) releases its holds. A file whose
  last hold is released is deleted at once.
- A file that no chat holds expires as today (`file_ttl_hours`, default 1).
- An account can hold only its own files. An id that is unknown, expired or another account's is ignored.
- Deleting a file by hand (PDF Merger, Media Downloader) still works for a held file. This also frees space.
- Held files count toward the account's size cap (`max_session_mb`: 500 MB for the shared store, 2 GB for media
  downloads). A full account gets: "Your files would use more than N MB. Delete old chats or files to free space."
- Sharing a chat gives its viewers no new file access.
- Files that expired before this change stay lost. A live file of an older chat is held the next time that chat is
  saved. There is no backfill.

## Part 1: holds

### Armory

- `SessionFileStore` gains the holds, so the shared store and the media download store both have them. A sidecar gains
  `holders` (chat ids, default empty, so old sidecars still load). `get`, `list` and the quota treat a held file as
  live; the sweeper skips it.
- A listing or inspect reply marks a held file `kept: true`. Its `expires_at` is reported as now plus the lifetime, so
  clients that hide expired files keep showing it.
- New core routes, for the Stronghold service only, with the account in the body because they also run in the
  background, where no user request exists:

| Route | Body | Does |
|---|---|---|
| `POST /holds` | `{uid, chat_id, file_ids}` (at most 500 ids) | holds those of the account's live files |
| `POST /holds/release` | `{uid, chat_ids}` or `{uid, all: true}` | releases, then deletes files with no hold left |

- Both routes act on both stores. When a store cannot be reached (media downloader not loaded), the route answers 503
  after doing the other store, and the caller retries. Both calls are safe to repeat.
- `citadel_auth` adds `/holds` to what Stronghold may call on Armory, and to no other caller. Every copy of
  `citadel_auth` changes together.

### Stronghold

- One small function finds the file ids (`f_` and 32 hex characters) in a list of messages, skipping the listing tools'
  results.
- Every transcript save (`put`, `replace_messages`, and so `branch`) queues a hold; removing a chat that queued one
  queues a release. Saving or deleting a chat never waits for Armory and never fails because of it.
- The queue is a collection `chat_file_holds`, added to `schema/catalog.py` and `schema/models.py`: one document per
  chat (and one per account being removed), so a newer call replaces an older one. A hold carries every file id of the
  transcript, sent in groups of 500; a transcript with no file id queues nothing.
- One background task sends the documents one at a time and retries with a growing delay until Armory accepts them, so
  a restart loses nothing. It removes a document only when it was not replaced meanwhile. A hold whose chat is gone is
  dropped; a release for a chat id that exists again is dropped.

If Armory stays unreachable for longer than a file's lifetime, a new file can expire before its hold arrives.

## Part 2: links and Ember

- A signed download link in an old answer stops working after one hour, even for a held file. Ember opens a file link
  in a chat by its file id instead, through Portcullis, signed in:
  - shared store: new `GET /api/attachments/files/{file_id}/download` (`files.download`), streaming Armory's
    owner-checked content as an attachment;
  - media files: the existing `/api/media/files/{file_id}/download`.
- Only links ending in `/media/files/{file_id}/download` (media) or any other `/files/{file_id}/download` (shared
  store, including `/pdf/files/...`), with or without a query, where the id is `f_` and 32 hex characters, are
  rewritten. Others are left alone.
- Ember drops the composer note "file expired: attach it again", which reads the hour printed in the old attachment
  line. A file that is really gone is still reported by the preview and the tools.
- PDF Merger and Media Downloader pages show "Kept with a chat" for a held file. Their retention notes say files used in
  a chat are kept until the chat is removed.
- Armory Admin's help text for "Keep a file for" says it applies to files no chat uses.
- Needs a new installer.

## Part 3: server log downloads

- `tool_srv_getAppLogs` writes the log into the shared store as a text file of the caller, instead of the in-memory
  registry. Its marker keeps the `[[DOWNLOAD ...]]` form with the file id as the path and no `expires`.
- `GET /download?path=<id>` serves the stored file to its owner. The in-memory download registry is removed.
- The tool's message no longer promises a time limit.
- A full account gets the tool's normal reply with the size-cap message and no download.

## Part 4: generated speech

Bard keeps its audio for a limited time and Bard is not changed.

- When a turn ends, for each successful `tool_bard_speak` step Stronghold copies the audio from Bard into the shared
  store as the caller, and adds `kept_file_id` to the step's result before the answer is saved. The hold then follows
  from Part 1.
- The copy has a time limit of 20 seconds per turn. When it fails (Bard or Armory unavailable, file over the upload
  cap, account full), the answer is saved without `kept_file_id` and plays from Bard as long as Bard keeps it.
- Ember plays the kept copy when `kept_file_id` is present, else Bard's file. An older Ember ignores the field.
- The read-aloud button on answers is not a chat file and is not copied.
- Needs a new installer.

## Out of scope

Backfilling old chats, a storage usage meter, per-user size caps, files held by Scribe or Reader, saved notes and
projects holding files, and file access for viewers of shared chats.

## Errors

| Case | Result |
|---|---|
| Armory down while saving or deleting a chat | chat action succeeds; the call is retried |
| Hold for an unknown or foreign id | ignored |
| Account full at upload or download | refused with the size-cap message |
| Held file deleted by hand | chat keeps its text; preview and tools report the file as unavailable |

## Tests

Each part adds tests for its own new logic and runs only those files. Every new route tests that another account's file
is not touched and that a caller other than the intended service is refused.

| Part | Covers |
|---|---|
| 1 | holds in both stores, expiry, release and delete, quota, old sidecars, routes; Stronghold id finding, queue, retry, every removal path |
| 2 | Portcullis download route and permission; Ember link rewriting, removed note, kept label |
| 3 | log stored and served to its owner only |
| 4 | copy, failure leaves the answer intact; Ember picks the kept copy |

## Order and rollout

| Part | Redeploy |
|---|---|
| 1 | Armory, Stronghold, and every service with a `citadel_auth` copy |
| 2 | Armory, Armory Admin, Portcullis, Ember |
| 3 | Armory |
| 4 | Stronghold, Ember |

Part 1 alone fixes tools failing on older files.
