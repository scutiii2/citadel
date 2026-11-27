# Reading scanned PDFs: Reader first, else attach pages

Date: 2026-11-27. Status: design approved in chat, spec under review. Nothing built.

## Why

- A scanned PDF has no text layer. Stronghold stores it and sends the model no text.
- "Read with OCR" uploads the file to Reader and tells the model to call `tool_ocr_parse`. No shipped agent lists
  `ocr__*`, so that instruction cannot be followed.
- Images already reach the model as pictures. PDF pages do not.

## Goal

A scanned PDF is read without a click. Reader reads it when Reader can. Otherwise the model is shown its pages.

## Flow

```text
upload -> Stronghold stores the file in Armory
       -> PDF with no text preview?
            Reader answers          -> its text is the attachment text
            no Reader / any failure -> file line gets "scan"
                                       -> Legion fetches pages from Armory and shows them to the model
```

The choice is made in Stronghold before the model runs. No agent calls an OCR tool.

## Stronghold

### Upload (`POST /attachments/file`)

- A file is a scan when it is a `.pdf`, Armory stored it, and text extraction returned nothing.
- For a scan, one shared function uploads the bytes to the existing Reader connection (`/connections/reader/files`),
  then parses (`/connections/reader/parse`). The name sent to Reader is `document.pdf`, because that connection
  refuses non-ASCII names.
- Both calls share a 110 second budget.
- The text is cut at the same limit as every other attachment (`MAX_TEXT_CHARS`) and marked `truncated`.
- No Reader connection, a refusal (for example more than 30 pages), an outage, a timeout or empty text all give the
  page fallback. The upload never fails because of OCR.
- The reply gains `read`: `"reader"`, `"pages"`, or `null` for a file that needed neither.
- The activity log records which path ran. It never holds document text.

### Button (`POST /attachments/document`)

The same function, for an image or PDF the user asks to have read. It no longer returns a Reader file id. The reply is
`{filename, text, char_count, truncated, read}`; `read` is `"pages"` with empty text when Reader cannot read it.

## Portcullis

`/attachments/document` gets the same 150 second timeout as `/attachments/file`.

## Armory

- `tool_files_view(file_id, page=None)` also returns one page of an owned PDF. `page` counts from 1 and is required for
  a PDF. It stays hidden and read-only.
- New dependency `pypdfium2`. PDFium is not thread-safe, so one lock guards drawing.
- A page is drawn with a long edge of at most 1568 pixels and returned as JPEG, which keeps ten pages small in one
  model request.
- A missing page number, a page outside the file, or a file that is not an image or PDF is an error.

## Legion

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

## Ember

- The file line gets `scan` when the reply says `read: "pages"`. The file line stays the first line of the attachment,
  because delegation reads it from there.
- With `read: "reader"`, the returned text replaces the "no text preview" line.
- The chip says which path ran: "read by Reader", or "pages attached" ("first 10 of 12 pages attached").
- The button appears for an image or a PDF with text. A scan was already handled at upload.
  - Reader ready: "Read with OCR". The result replaces the text under the file line.
  - Reader not ready: "Attach pages" on a stored PDF, which adds `scan` to its file line. No button on an image, which
    the model already sees.
  - Reader asked and `read` is `"pages"`: a PDF gets `scan`; an image shows that Reader could not read it.
- The `[Document file_id: ...]` line and its `tool_ocr_parse` instruction are no longer written. Saved chats still
  display.

## Errors

| Case | Result |
|---|---|
| Reader missing, down, refusing or too slow | pages are attached |
| Password-protected or damaged PDF | refused at upload, as today |
| Armory cannot store a scan | upload error, as today |
| File expired | the model is told the pages could not be loaded |
| Gateway without image support | the turn fails with the gateway's error |

## Tests

| Area | File | Covers |
|---|---|---|
| Stronghold | `tests/test_attachments.py` | scan with Reader, without Reader, Reader failure; text PDF skips Reader |
| Armory | `tests/test_user_files.py`, `tests/test_files_capability.py` | page drawn; page out of range; wrong kind |
| Legion | `tests/test_images.py` | scan references; 10 page limit; missing pages note |
| Portcullis | `tests/test_attachments.py` | document route timeout |
| Ember | `attachments.test.ts`, `ChatInput.test.ts` | file line; button labels and states |

## Effects

- Scanned PDFs now go to Reader without a click, when Reader is connected.
- Reader works only with its connection saved in Stronghold Admin under tool services.
- Armory needs a rebuilt image. Ember needs a new installer and a `live` publish.

## Out of scope

- Removing Reader, or changing the Reader service.
- Choosing which pages to attach, or reading past page 10 without Reader.
- Reading past the attachment text limit.
- Mixed PDFs are not detected: a PDF with some text is read as text. The button covers it.
