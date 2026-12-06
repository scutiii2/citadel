# capabilities/generator/

Generate random passwords, passphrases, PINs, colors, one-time codes, and ATS-friendly resumes. Create TOTP secrets and show their current codes.

## Tools

| Tool | Purpose | Connection |
| --- | --- | --- |
| `tool_gen_generatePassword` | Random password with chosen character types. | Local |
| `tool_gen_generatePassphrase` | Random-word passphrase. | Local |
| `tool_gen_generatePin` | Random numeric PIN or one-time code. | Local |
| `tool_gen_generateColor` | Random sRGB color as a hex code with HSV wheel coordinates. | Local |
| `tool_gen_pickItems` | One random entry per round, with optional weights and elimination. | Local |
| `tool_gen_generateTotpSecret` | New TOTP secret and otpauth:// URI. | Local |
| `tool_gen_getTotpCode` | Current TOTP code for a secret. | Local |
| `tool_gen_atsResume` | Generate ATS-friendly resume in DOCX, PDF, Markdown and/or HTML. | Local |

## Slash commands

| Tool | Slash command | Parameters |
| --- | --- | --- |
| `tool_gen_generatePassword` | `/gen password` | <ul><li>`length` - optional, default `20`. Password length (8 to 128).</li><li>`use_upper` - optional, default `true`. Include A-Z.</li><li>`use_lower` - optional, default `true`. Include a-z.</li><li>`use_digits` - optional, default `true`. Include 0-9.</li><li>`use_symbols` - optional, default `true`. Include symbols.</li><li>`exclude_ambiguous` - optional, default `false`. Leave out look-alike characters (I l 1 O 0 o).</li><li>`email_to` - optional. Email address(es), comma-separated, to send the value to instead of showing it.</li></ul> |
| `tool_gen_generatePassphrase` | `/gen passphrase` | <ul><li>`words` - optional, default `6`. How many words (3 to 12).</li><li>`separator` - optional, default `-`. Text between words (up to 3 characters).</li><li>`capitalize` - optional, default `false`. Capitalise each word.</li><li>`add_number` - optional, default `false`. Append one random digit.</li><li>`email_to` - optional. Email address(es), comma-separated, to send the value to instead of showing it.</li></ul> |
| `tool_gen_generatePin` | `/gen pin` | <ul><li>`length` - optional, default `6`. How many digits (4 to 12).</li><li>`email_to` - optional. Email address(es), comma-separated, to send the value to instead of showing it.</li></ul> |
| `tool_gen_generateColor` | `/gen color` | None |
| `tool_gen_pickItems` | MCP only | `pool` (1–500 entries, up to 200 characters each), `rounds` (1–100), `eliminations` (default `true`), optional matching `weights` (whole numbers 1–1000, default equal). Duplicate labels represent separate entries. |
| `tool_gen_generateTotpSecret` | `/gen totp_secret` | <ul><li>`issuer` - optional. Service name shown in the authenticator app.</li><li>`account` - optional. Account name shown in the authenticator app.</li><li>`email_to` - optional. Email address(es), comma-separated, to send the value to instead of showing it.</li></ul> |
| `tool_gen_getTotpCode` | `/gen totp` | <ul><li>`secret` - required. Base32 TOTP secret.</li><li>`digits` - optional, default `6`. Code length (6 to 8).</li><li>`period` - optional, default `30`. Seconds each code stays valid (15 to 120).</li><li>`email_to` - optional. Email address(es), comma-separated, to send the value to instead of showing it.</li></ul> |
| `tool_gen_atsResume` | MCP only | `resume` (structured resume data with name, contact, experience, education, skills, certifications, projects), `formats` (list of `docx`, `pdf`, `markdown`, `html`; default `docx`), `font` (default `Calibri`) |

## ATS Resume

`tool_gen_atsResume` generates an ATS-friendly resume from structured data. The output is one column with standard section headings (Summary, Experience, Education, Skills, Certifications, Projects), no tables or images, using Calibri/Arial/Times New Roman fonts. The download link expires after the default TTL.

## Typical workflow

| Sequence | Tool | Explanation |
| --- | --- | --- |
| 1 | `tool_gen_generateTotpSecret` | Create a secret and add it to an authenticator app. |
| 2 | `tool_gen_getTotpCode` | Show the current code for that secret. |

## Emailing a value

Credential tools accept optional `email_to` (comma-separated addresses). They send the value through the Email capability and return empty value fields, `emailed_to` and a delivery confirmation. They validate addresses before generating a value and raise if delivery fails. Ember asks for approval before running these tools in Auto mode. Color generation returns its value directly and declares `readOnlyHint`.

## Page

Ember's Generator page at `/generator` requires `tools.execute`. Each generator opens in a drawer. Color animates a marker across the spectrum wheel and shows the hex code and a copy button after it lands. Credential generators show a strength bar when the result includes `entropy_bits`.

## Configuration

No config or secrets, and nothing is stored: no files, no database, no audit trail.

- All randomness comes from Python's `secrets` module (the OS CSPRNG).
- Passwords carry at least one character of every chosen type. `entropy_bits` is the pool-size estimate.
- Passphrases draw from `utils/wordlist.py`: the EFF long word list (7,776 words, about 12.9 bits each), so 6 words is about 78 bits. Four entries contain a hyphen (`drop-down`, `felt-tip`, `t-shirt`, `yo-yo`); use a separator other than `-` if a passphrase must be split back into words.
- The word list is © 2016 Electronic Frontier Foundation, licensed [CC BY 3.0 US](https://creativecommons.org/licenses/by/3.0/us/), from <https://www.eff.org/files/2016/07/18/eff_large_wordlist.txt>. The words are unchanged; only the dice numbers were dropped.
- `tool_gen_generatePin` returns `entropy_bits` with the digits. It is also the random one-time code: plain digits with no time window. The caller must keep and check it.
- TOTP follows RFC 6238 (HMAC-SHA1, 30 s, 6 digits by default), so codes match Google Authenticator and similar apps.

**Privacy.** Without `email_to`, a generated value, and a TOTP secret passed to `tool_gen_getTotpCode`, travels through the chat and the agent transcript like any other tool result or argument. The tool does not log or store it, but chat history and agent logs may. Treat a value generated here as visible to whoever can read that chat; do not use it for something that must stay secret from them.

Toggle: `"gen"` in the Capabilities page (stored in `.data/armory/settings.db`).
