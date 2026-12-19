from __future__ import annotations

import asyncio
import email
import imaplib
import re
import smtplib
from email.header import decode_header, make_header
from email.message import EmailMessage
from email.utils import parseaddr
from typing import Any

from imos.adapters.messaging.common import BaseMessagingAdapter


class EmailAdapter(BaseMessagingAdapter):
    """IMAP/SMTP email connector with read-only search and approval-gated replies."""

    def __init__(self, name: str = "email", config: dict[str, Any] | None = None) -> None:
        super().__init__(name=name, config=config)
        self.provider = (config or {}).get("EMAIL_PROVIDER", "smtp")
        self.address = (config or {}).get("EMAIL_ADDRESS", "")
        self.password = (config or {}).get("EMAIL_PASSWORD", "")
        self.smtp_server = (config or {}).get("EMAIL_SMTP_SERVER", "smtp.gmail.com")
        self.smtp_port = int((config or {}).get("EMAIL_SMTP_PORT", 587))
        self.imap_server = (config or {}).get("EMAIL_IMAP_SERVER", "imap.gmail.com")
        self.imap_port = int((config or {}).get("EMAIL_IMAP_PORT", 993))
        self.default_recipient = (config or {}).get("default_recipient", self.address)

    async def connect(self) -> bool:
        if not await self.health_check():
            self.status = "error"
            return False
        return await super().connect()

    async def health_check(self) -> bool:
        return bool(self.address and self.password)

    def _connect_imap(self):
        imap = imaplib.IMAP4_SSL(self.imap_server, self.imap_port)
        imap.login(self.address, self.password)
        imap.select("INBOX")
        return imap

    @staticmethod
    def _decode_header(value: str | None) -> str:
        if not value:
            return ""
        try:
            return str(make_header(decode_header(value)))
        except Exception:
            return str(value)

    @staticmethod
    def _extract_text(message: email.message.Message) -> str:
        parts = message.walk() if message.is_multipart() else [message]
        chunks: list[str] = []
        for part in parts:
            if part.get_content_maintype() != "text" or part.get_content_disposition() == "attachment":
                continue
            if part.get_content_subtype() != "plain":
                continue
            payload = part.get_payload(decode=True)
            if payload is None:
                raw = part.get_payload()
                if isinstance(raw, str):
                    chunks.append(raw)
                continue
            charset = part.get_content_charset() or "utf-8"
            chunks.append(payload.decode(charset, errors="replace"))
        return "\n".join(chunks).strip()[:20000]

    def _fetch_raw_message(self, imap, message_id: str):
        identifier = str(message_id).strip()
        if not re.fullmatch(r"[0-9]{1,20}", identifier):
            raise ValueError("Email message IDs must be numeric IMAP identifiers.")
        status, data = imap.fetch(identifier, "(BODY.PEEK[])")
        if status != "OK":
            raise RuntimeError(f"Unable to fetch email message {message_id}")
        raw = next((item[1] for item in data if isinstance(item, tuple) and len(item) > 1), None)
        if not raw:
            raise RuntimeError(f"Email message {message_id} was empty or unavailable")
        return email.message_from_bytes(raw)

    async def search_messages(self, query: str = "ALL", limit: int = 20) -> Any:
        """Search the inbox using IMAP search criteria and return message headers."""
        safe_limit = max(1, min(int(limit), 50))
        criteria = str(query or "ALL").strip() or "ALL"
        if any(ord(char) < 32 or ord(char) == 127 for char in criteria):
            raise ValueError("IMAP search criteria cannot contain control characters.")

        def _search():
            rows = []
            with self._connect_imap() as imap:
                status, data = imap.search(None, criteria)
                if status != "OK":
                    raise RuntimeError("IMAP email search failed")
                ids = data[0].split()[-safe_limit:]
                for message_id in reversed(ids):
                    msg = self._fetch_raw_message(imap, message_id.decode("ascii", errors="ignore"))
                    rows.append({
                        "id": message_id.decode("ascii", errors="ignore"),
                        "message_id": str(msg.get("Message-ID", "")),
                        "thread_headers": {
                            "in_reply_to": str(msg.get("In-Reply-To", "")),
                            "references": str(msg.get("References", "")),
                        },
                        "subject": self._decode_header(msg.get("Subject")),
                        "from": self._decode_header(msg.get("From")),
                        "to": self._decode_header(msg.get("To")),
                        "date": str(msg.get("Date", "")),
                    })
            return rows

        return await asyncio.to_thread(_search)

    async def fetch_messages(self) -> Any:
        return await self.search_messages("ALL", 20)

    async def get_message(self, message_id: str) -> Any:
        """Read one email by its current INBOX IMAP message identifier."""
        def _get():
            with self._connect_imap() as imap:
                msg = self._fetch_raw_message(imap, message_id)
                return {
                    "id": str(message_id),
                    "message_id": str(msg.get("Message-ID", "")),
                    "in_reply_to": str(msg.get("In-Reply-To", "")),
                    "references": str(msg.get("References", "")),
                    "subject": self._decode_header(msg.get("Subject")),
                    "from": self._decode_header(msg.get("From")),
                    "to": self._decode_header(msg.get("To")),
                    "date": str(msg.get("Date", "")),
                    "body": self._extract_text(msg),
                }

        return await asyncio.to_thread(_get)

    async def reply_to_message(self, message_id: str, message: str) -> Any:
        """Reply to the sender of an existing email, preserving its thread headers."""
        def _reply():
            with self._connect_imap() as imap:
                original = self._fetch_raw_message(imap, message_id)

            recipient = parseaddr(str(original.get("Reply-To") or original.get("From") or ""))[1]
            if not recipient:
                raise ValueError("The original email does not contain a valid reply address.")

            original_subject = self._decode_header(original.get("Subject"))
            subject = original_subject if original_subject.lower().startswith("re:") else f"Re: {original_subject}"
            original_message_id = str(original.get("Message-ID", "")).strip()
            references = " ".join(
                part for part in (str(original.get("References", "")).strip(), original_message_id) if part
            )

            reply = EmailMessage()
            reply["From"] = self.address
            reply["To"] = recipient
            reply["Subject"] = subject
            if original_message_id:
                reply["In-Reply-To"] = original_message_id
            if references:
                reply["References"] = references
            reply.set_content(str(message))

            with smtplib.SMTP(self.smtp_server, self.smtp_port, timeout=30) as smtp:
                smtp.starttls()
                smtp.login(self.address, self.password)
                smtp.send_message(reply)
            return {"to": recipient, "subject": subject, "status": "sent", "threaded": bool(original_message_id)}

        return await asyncio.to_thread(_reply)

    async def send_message(self, message: str, channel: str | None = None) -> Any:
        def _send():
            msg = EmailMessage()
            msg["From"] = self.address
            msg["To"] = channel or self.default_recipient
            msg["Subject"] = "[IMOS] Notification"
            msg.set_content(message)
            with smtplib.SMTP(self.smtp_server, self.smtp_port, timeout=30) as smtp:
                smtp.starttls()
                smtp.login(self.address, self.password)
                smtp.send_message(msg)
            return {"to": channel or self.default_recipient, "status": "sent"}

        return await asyncio.to_thread(_send)
