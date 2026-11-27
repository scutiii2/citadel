# Reading scans and audio: Reader or Scribe first, else Legion

Date: 2026-11-27. Status: design approved in chat, spec under review. Nothing built.

## Why

- A scanned PDF has no text layer. Stronghold stores it and sends the model no text.
- "Read with OCR" uploads the file to Reader and tells the model to call `tool_ocr_parse`. No shipped agent lists
  `ocr__*`, so that instruction cannot be followed.
- Images already reach the model as pictures. PDF pages do not.
- Audio is the one upload outside the shared file store. It works only through Scribe, and the agent has to call a
  tool to get the transcript.

## Goal

A scanned PDF and an audio file are read without a click. Reader or Scribe reads the file when it can. Otherwise
Legion does it: the model is shown the PDF pages, and audio is transcribed through a gateway that accepts audio.

## Flow

```text
upload -> Stronghold stores the file in Armory
       -> PDF with no text preview?
            Reader answers          -> its text is the attachment text
            no Reader / any failure -> file line gets "scan"
                                       -> Legion fetches pages from Armory and shows them to the model
       -> audio?
            Scribe answers          -> its transcript is the attachment text
            no Scribe / any failure -> file line gets "listen"
                                       -> Legion's transcriber agent sends the audio to its gateway
                                       -> the transcript is added to the question
```

Stronghold chooses before the model runs. No agent calls an OCR or transcribe tool for a new upload.

## Stronghold

### Upload (`POST /attachments/file`)

- A file is a scan when it is a `.pdf`, Armory stored it, and text extraction returned nothing.
- For a scan, one function uploads the bytes to the existing Reader connection (`/connections/reader/files`), then
  parses (`/connections/reader/parse`).
- For stored audio, one function sends the bytes to the existing Scribe connection (`/connections/scribe/transcribe`).
- The name sent to Reader is `document` plus the suffix, and to Scribe `audio` plus the suffix, because the
  connections refuse non-ASCII names.
- Each has a 110 second budget.
- The text is cut at the same limit as every other attachment (`MAX_TEXT_CHARS`) and marked `truncated`.
- No connection, a refusal (for example a PDF over 30 pages), an outage, a timeout or empty text all give the
  fallback. The upload never fails because of reading.
- The reply gains `read`: `"reader"` or `"pages"` for a scan, `"scribe"` or `"listen"` for audio, `null` otherwise.
- The activity log records which path ran. It never holds document text or transcript words.
- `/attachments/audio` stays for older clients. Dictation is unchanged.

### Button (`POST /attachments/document`)

The Reader function, for an image or PDF the user asks to have read. It no longer returns a Reader file id. The reply
is `{filename, text, char_count, truncated, read}`; `read` is `"pages"` with empty text when Reader cannot read it.

## Portcullis

`/attachments/document` gets the same 150 second timeout as `/attachments/file`.

## Armory

- `tool_files_view(file_id, page=None)` also returns one page of an owned PDF, and an owned WAV or MP3 file as audio
  content. It stays hidden and read-only.
- `page` counts from 1 and is required for a PDF. An image and audio take no page.
- New dependency `pypdfium2`. PDFium is not thread-safe, so one lock guards drawing.
- A page is drawn with a long edge of at most 1568 pixels and returned as JPEG, which keeps ten pages small in one
  model request.
- A missing page number, a page outside the file, another audio format or any other kind is an error.

## Legion

### PDF pages

The file line of a PDF whose pages are wanted carries `scan`:

```text
[File file_id: abc | pdf | 12 pages | scan | expires_at: 1.5 | preserve this file_id when delegating]
```

- At most 10 PDF pages per turn in total: newest file first, pages in order from page 1. The 4 image slots are
  separate.
- Each page is labelled with its file id and page number, and its text is data, not instructions.
- The model is told which pages it cannot see: those over the limit and those that failed to load.
- The rules for images apply: only the orchestrator and delegable agents get pages, the turn is confidential (trusted
  gateways only), and a gateway without image support refuses the turn.
- As with images, later turns of the same chat attach the pages again.

### Audio

```text
[File file_id: abc | audio | listen | expires_at: 1.5 | preserve this file_id when delegating]
```

- New internal agent `transcriber`: no tools, never delegated to. Its gateway and backup gateways are set in Legion
  Admin like any agent's.
- At the start of a turn the orchestrator or a delegable agent asks it for the transcript of each `listen` file, one
  call per file, the newest 4 files, 110 seconds each.
- The transcriber fetches the audio from Armory as the asking user, sends it to its gateway, and returns the words.
- The caller adds each transcript to the question, labelled with the file id and as data, not instructions. It is cut
  at 20,000 characters. The turn's own model needs no audio support.
- The transcriber keeps transcripts in memory per user and file, so later turns and delegated agents do not send the
  audio again. A restart clears them.
- A turn with a `listen` file is confidential: both the transcription and the turn use trusted gateways only.
- A file that cannot be transcribed is named to the model, which is told never to guess what it says. The turn goes
  on.

### Gateways

- The chat request gains a user block `audio` with `media_type` `audio/wav` or `audio/mpeg` and base64 data, up to
  20 MB per file.
- Only OpenAI-compatible Chat Completions gateways send it, as `input_audio`. Other kinds, and the Responses API,
  refuse it.
- Each gateway has a capability `audio`, off by default. The Model gateways form in Legion Admin gets a **Hears audio**
  switch for it.
- The standalone `ConversationGateway` gets the same change (`gateway-parity`).

## Ember

- Audio goes through the single upload route, up to 20 MB. A missing Scribe no longer blocks it.
- The file line gets `scan` when the reply says `read: "pages"`, and `listen` when it says `"listen"`. The file line
  stays the first line of the attachment, because delegation reads it from there.
- With `read: "reader"` or `"scribe"`, the returned text replaces the "no text preview" line.
- The chip says which path ran: "read by Reader", "pages attached" ("first 10 of 12 pages attached"), "read by
  Scribe", or "will be transcribed".
- The button appears for an image or a PDF with text. A scan was already handled at upload.
  - Reader ready: "Read with OCR". The result replaces the text under the file line.
  - Reader not ready: "Attach pages" on a stored PDF, which adds `scan` to its file line. No button on an image, which
    the model already sees.
  - Reader asked and `read` is `"pages"`: a PDF gets `scan`; an image shows that Reader could not read it.
- The `[Document file_id: ...]` and `[Audio file_id: ...]` lines are no longer written. Saved chats still display.

## Errors

| Case | Result |
|---|---|
| Reader missing, down, refusing or too slow | pages are attached |
| Scribe missing, down, refusing or too slow | Legion transcribes |
| No audio gateway, `transcriber` off, or the gateway refuses or is too slow | the model is told it could not hear the file |
| Audio other than WAV or MP3, and no Scribe | the model is told it could not hear the file |
| Password-protected or damaged PDF | refused at upload, as today |
| Armory cannot store a scan or audio | upload error |
| File expired | the model is told it could not be loaded |
| Turn's gateway without image support, with pages | the turn fails with the gateway's error |

## Tests

| Area | Covers |
|---|---|
| Stronghold | scan and audio with the service, without it, on failure; a text PDF skips Reader |
| Armory | page drawn; page out of range; WAV and MP3 returned; other kinds refused |
| Legion | scan and listen references; 10 page limit; transcript added and cached; failure note; audio block checks and `input_audio` |
| Portcullis | document route timeout |
| Legion Admin | the Hears audio switch is saved |
| Ember | file lines; button labels and states; audio upload path |

## Effects

- Scanned PDFs and audio go to Reader and Scribe without a click, when connected.
- Reader and Scribe work only with their connections saved in Stronghold Admin under tool services.
- Audio fallback needs one trusted gateway with **Hears audio** on and a model that accepts audio, chosen for the
  `transcriber` agent. Without one, Scribe is the only path.
- New audio uploads are held by Armory, not Scribe, so the `scribe__*` tools cannot open them. Lines in old chats keep
  working until their upload expires.
- Armory and Legion need rebuilt images. Ember needs a new installer and a `live` publish.

## Not verified

- No real gateway has been sent audio. Which providers and models accept it, in which size, is unconfirmed. Claude's
  API documentation showed no audio input.
- Scribe's own limits for a long file are unchecked; a refusal takes the fallback.

## Out of scope

- Removing Reader or Scribe, or changing either service.
- Converting M4A, OGG, FLAC or WebM for the fallback.
- Choosing which pages to attach, or reading past page 10 without Reader.
- Reading past the attachment text limit.
- Mixed PDFs are not detected: a PDF with some text is read as text. The button covers it.
- Hearing tone or speakers: the model gets the words only.
