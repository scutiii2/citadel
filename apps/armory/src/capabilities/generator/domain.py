"""Password, passphrase, PIN, color and TOTP generation from `secrets` (OS CSPRNG).
Nothing is stored or logged; with `email_to` the value is emailed and left out of the result."""

from __future__ import annotations

import base64
import binascii
from bisect import bisect_right
import colorsys
import hashlib
import hmac
import math
import secrets
import string
import struct
import time
from itertools import accumulate
from urllib.parse import quote, urlencode

from src.capabilities.generator.contract import (
    AtsResumeResult,
    ColorResult,
    PassphraseResult,
    PasswordResult,
    PickerResult,
    PinResult,
    TotpCodeResult,
    TotpSecretResult,
)
from src.capabilities.generator.utils import ats_resume
from src.capabilities.generator.utils.wordlist import WORDS
from src.services import downloads, identity_context
from src.services.email import delivery as email_delivery
from src.services.email.recipients import parse_recipients

SYMBOLS = "!@#$%^&*()-_=+[]{};:,.?"
AMBIGUOUS = set("Il1O0o")
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128
TOTP_SECRET_BYTES = 20  # 160 bits, the RFC 4226 recommendation
MAX_PICKER_ITEMS = 500
MAX_PICKER_ROUNDS = 100
MAX_PICKER_ITEM_LENGTH = 200
MAX_PICKER_WEIGHT = 1000


def _entropy_bits(pool_size: int, picks: int) -> float:
    return round(picks * math.log2(pool_size), 1)


def _recipients(email_to: str) -> list[str]:
    """Validated addresses from a comma-separated `email_to`; empty when not emailing.
    Checked before anything is generated, so a bad address wastes nothing."""
    if not email_to.strip():
        return []
    if any(ord(char) < 32 or ord(char) == 127 for char in email_to):
        raise ValueError("email_to must not contain control characters.")
    try:
        return parse_recipients(email_to)
    except ValueError:
        raise ValueError("email_to must hold valid email addresses separated by commas.") from None


def _email_instead(result, recipients: list[str], label: str, lines: list[str], hidden: tuple[str, ...]):
    """Email `lines` to `recipients` and return `result` with the `hidden` fields emptied.
    Delivery errors propagate: the value is never returned when it was not sent."""
    if not recipients:
        return result
    body = f"Your requested {label}:\n\n" + "\n".join(lines) + "\n\nThis message is the only copy: it is not stored anywhere."
    email_delivery.deliver_email(recipients, f"Your {label}", body, capability_alias="generator")
    sent_to = ", ".join(recipients)
    return result.model_copy(update={
        **{field: None for field in hidden},
        "emailed_to": sent_to,
        "message": f"Emailed the {label} to {sent_to}. It is not shown here and not stored.",
    })


class GeneratorDesk:
    """Random picks, colors, credentials, and TOTP secrets and codes."""

    def pick_items(
        self, pool: list[str], rounds: int, eliminations: bool = True, weights: list[int] | None = None,
    ) -> PickerResult:
        """Draw by original entry index so identical labels remain distinct."""
        if not 1 <= len(pool) <= MAX_PICKER_ITEMS or any(
            not item.strip() or len(item) > MAX_PICKER_ITEM_LENGTH for item in pool
        ):
            raise ValueError(f"Enter 1 to {MAX_PICKER_ITEMS} nonblank entries of at most {MAX_PICKER_ITEM_LENGTH} characters each.")
        if not 1 <= rounds <= MAX_PICKER_ROUNDS:
            raise ValueError(f"Choose 1 to {MAX_PICKER_ROUNDS} rounds.")
        if eliminations and rounds > len(pool):
            raise ValueError("With eliminations on, rounds cannot exceed the number of entries.")
        if weights is not None and (
            len(weights) != len(pool) or any(not 1 <= weight <= MAX_PICKER_WEIGHT for weight in weights)
        ):
            raise ValueError(f"Supply one whole-number weight from 1 to {MAX_PICKER_WEIGHT} for each entry.")

        active_weights = list(weights) if weights is not None else [1] * len(pool)
        cumulative = list(accumulate(active_weights))
        indices = []
        for _ in range(rounds):
            index = bisect_right(cumulative, secrets.randbelow(cumulative[-1]))
            indices.append(index)
            if eliminations:
                active_weights[index] = 0
                cumulative = list(accumulate(active_weights))

        chosen = [pool[index] for index in indices]
        return PickerResult(chosen=chosen, indices=indices, message="Chosen items:\n" + "\n".join(
            f"{round_number}. {item}" for round_number, item in enumerate(chosen, 1)
        ))

    def generate_color(self) -> ColorResult:
        """Sample an sRGB color and describe its exact position on an HSV wheel."""
        rgb = secrets.token_bytes(3)
        red, green, blue = rgb
        hue, saturation, brightness = colorsys.rgb_to_hsv(red / 255, green / 255, blue / 255)
        color = "#" + rgb.hex().upper()
        return ColorResult(
            color=color, hue=hue * 360, saturation=saturation,
            brightness=brightness, message=f"Generated color {color}.",
        )

    def generate_password(self, 
        length: int = 20,
        use_upper: bool = True,
        use_lower: bool = True,
        use_digits: bool = True,
        use_symbols: bool = True,
        exclude_ambiguous: bool = False,
        email_to: str = "",
    ) -> PasswordResult:
        """Random password with at least one character from each chosen class."""
        recipients = _recipients(email_to)
        classes = [
            chars
            for enabled, chars in (
                (use_upper, string.ascii_uppercase),
                (use_lower, string.ascii_lowercase),
                (use_digits, string.digits),
                (use_symbols, SYMBOLS),
            )
            if enabled
        ]
        if exclude_ambiguous:
            classes = ["".join(c for c in chars if c not in AMBIGUOUS) for chars in classes]
        if not classes:
            raise ValueError("Pick at least one character type: upper, lower, digits or symbols.")
        if not MIN_PASSWORD_LENGTH <= length <= MAX_PASSWORD_LENGTH:
            raise ValueError(f"length must be between {MIN_PASSWORD_LENGTH} and {MAX_PASSWORD_LENGTH}.")

        pool = "".join(classes)
        chars = [secrets.choice(chars) for chars in classes]
        chars += [secrets.choice(pool) for _ in range(length - len(chars))]
        secrets.SystemRandom().shuffle(chars)
        password = "".join(chars)
        bits = _entropy_bits(len(pool), length)
        result = PasswordResult(
            password=password,
            length=length,
            entropy_bits=bits,
            message=f"Generated a {length}-character password (about {bits} bits). It is shown once and not stored.",
        )
        return _email_instead(result, recipients, "password", [password], ("password",))

    def generate_passphrase(self, 
        words: int = 6,
        separator: str = "-",
        capitalize: bool = False,
        add_number: bool = False,
        email_to: str = "",
    ) -> PassphraseResult:
        """Random words from the bundled list, optionally capitalised and with a trailing digit."""
        recipients = _recipients(email_to)
        if not 3 <= words <= 12:
            raise ValueError("words must be between 3 and 12.")
        if len(separator) > 3:
            raise ValueError("separator can be at most 3 characters.")

        picked = [secrets.choice(WORDS) for _ in range(words)]
        if capitalize:
            picked = [word.capitalize() for word in picked]
        passphrase = separator.join(picked)
        bits = _entropy_bits(len(WORDS), words)
        if add_number:
            passphrase += separator + str(secrets.randbelow(10))
            bits = round(bits + math.log2(10), 1)
        result = PassphraseResult(
            passphrase=passphrase,
            words=words,
            entropy_bits=bits,
            message=f"Generated a {words}-word passphrase (about {bits} bits). It is shown once and not stored.",
        )
        return _email_instead(result, recipients, "passphrase", [passphrase], ("passphrase",))

    def generate_pin(self, length: int = 6, email_to: str = "") -> PinResult:
        """Random digits, leading zeros kept. Also usable as a one-time code."""
        recipients = _recipients(email_to)
        if not 4 <= length <= 12:
            raise ValueError("length must be between 4 and 12.")
        pin = "".join(secrets.choice(string.digits) for _ in range(length))
        result = PinResult(
            pin=pin,
            length=length,
            entropy_bits=_entropy_bits(10, length),
            message=f"Generated a {length}-digit code. It is shown once and not stored.",
        )
        return _email_instead(result, recipients, "one-time code", [pin], ("pin",))

    def _decode_secret(self, secret: str) -> bytes:
        cleaned = "".join(secret.split()).upper().rstrip("=")
        if not cleaned:
            raise ValueError("secret is empty.")
        try:
            return base64.b32decode(cleaned + "=" * (-len(cleaned) % 8))
        except (binascii.Error, ValueError) as error:
            raise ValueError("secret is not valid base32 (letters A-Z and digits 2-7).") from error

    def _hotp(self, key: bytes, counter: int, digits: int) -> str:
        """RFC 4226 HOTP with HMAC-SHA1 and dynamic truncation."""
        digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
        offset = digest[-1] & 0x0F
        value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
        return str(value % 10**digits).zfill(digits)

    def generate_totp_secret(self, issuer: str = "", account: str = "", email_to: str = "") -> TotpSecretResult:
        """New random base32 secret plus the otpauth:// URI that imports it."""
        recipients = _recipients(email_to)
        secret = base64.b32encode(secrets.token_bytes(TOTP_SECRET_BYTES)).decode("ascii").rstrip("=")
        label = quote(f"{issuer}:{account}" if issuer and account else issuer or account or "account", safe="")
        params = {"secret": secret}
        if issuer:
            params["issuer"] = issuer
        uri = f"otpauth://totp/{label}?{urlencode(params, quote_via=quote)}"
        result = TotpSecretResult(
            secret=secret,
            otpauth_uri=uri,
            message="Generated a TOTP secret (SHA1, 6 digits, 30 s). Add it to an authenticator app now; it is shown once and not stored.",
        )
        lines = [f"Secret: {secret}", f"Import link: {uri}"]
        return _email_instead(result, recipients, "TOTP secret", lines, ("secret", "otpauth_uri"))

    def get_totp_code(self, secret: str, digits: int = 6, period: int = 30, at: float | None = None, email_to: str = "") -> TotpCodeResult:
        """Current RFC 6238 code for `secret`. `at` (unix seconds) is for tests."""
        recipients = _recipients(email_to)
        if digits not in (6, 7, 8):
            raise ValueError("digits must be 6, 7 or 8.")
        if not 15 <= period <= 120:
            raise ValueError("period must be between 15 and 120 seconds.")
        now = time.time() if at is None else at
        code = self._hotp(self._decode_secret(secret), int(now // period), digits)
        remaining = period - int(now % period)
        result = TotpCodeResult(
            code=code,
            seconds_remaining=remaining,
            period=period,
            message=f"Current code {code}, valid for {remaining} more seconds.",
        )
        return _email_instead(result, recipients, "TOTP code", [f"Code: {code} (valid for {remaining} more seconds)"], ("code",))

    def ats_resume(self, resume: ats_resume.ResumeData, formats: list[str] | None = None, font: str = "Calibri") -> AtsResumeResult:
        """Render a structured resume as ATS-friendly DOCX, PDF, Markdown and/or HTML. Does not store the files."""
        owner = identity_context.current_username()
        formats = list(dict.fromkeys(formats or ["docx"]))
        renderers = {
            "docx": lambda: ats_resume.render_docx(resume, font),
            "pdf": lambda: ats_resume.render_pdf(resume),
            "markdown": lambda: ats_resume.render_markdown(resume),
            "html": lambda: ats_resume.render_html(resume, font),
        }
        bad = [f for f in formats if f not in renderers]
        if bad:
            raise ValueError(f"formats must be from {', '.join(renderers)}, not {bad[0]!r}")
        rendered = [(f, renderers[f]()) for f in formats]  # render all first: one failure offers nothing
        offers = [(f, downloads.registry.offer(owner, ats_resume.file_name(resume, ats_resume.EXTENSIONS[f]), data)) for f, data in rendered]
        return AtsResumeResult(
            filename=offers[0][1].filename,
            formats=formats,
            size=sum(o.size for _, o in offers),
            download_markers=[downloads.marker(o, "RESUME") for _, o in offers],
            text=ats_resume.to_text(resume),
            message=f"Your resume is ready ({', '.join(formats)}). The download links work for {downloads.TTL_SECONDS // 60} minutes.",
        )


desk = GeneratorDesk()
