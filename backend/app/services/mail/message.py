"""One plain layout for every AV Suite mail: text and HTML from the same words."""

from __future__ import annotations

from dataclasses import dataclass, field
from html import escape
from typing import Sequence


@dataclass(frozen=True)
class MailMessage:
    # Not in repr: an address or a link must not reach a log by accident.
    to: str = field(repr=False)
    subject: str
    text: str = field(repr=False)
    html: str = field(repr=False)


_FOOTER = "AV Suite by Aarogya Virohan"
_FONT = "font-family:Arial,Helvetica,sans-serif"


def build_message(
    *,
    to: str,
    subject: str,
    title: str,
    paragraphs: Sequence[str],
    button: tuple[str, str] | None = None,
    after: Sequence[str] = (),
) -> MailMessage:
    """`button` is (label, link). `after` holds the paragraphs under the button."""
    text_parts = [title, *paragraphs]
    if button:
        text_parts.append(f"{button[0]}:\n{button[1]}")
    text_parts += [*after, _FOOTER]

    def p(value: str) -> str:
        return f'<p style="margin:0 0 16px;{_FONT};font-size:15px;line-height:1.6;color:#334155">{escape(value)}</p>'

    body = "".join(p(x) for x in paragraphs)
    if button:
        label, link = escape(button[0]), escape(button[1], quote=True)
        body += (
            f'<p style="margin:24px 0"><a href="{link}" style="display:inline-block;padding:13px 22px;'
            f'border-radius:10px;background:#1b7a53;color:#ffffff;{_FONT};font-size:15px;font-weight:bold;'
            f'text-decoration:none">{label}</a></p>'
            f'<p style="margin:0 0 16px;{_FONT};font-size:13px;line-height:1.6;color:#64748b">'
            f"If the button does not open, copy this address into your browser:<br>"
            f'<span style="word-break:break-all">{link}</span></p>'
        )
    body += "".join(p(x) for x in after)
    html = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(subject)}</title></head>"
        '<body style="margin:0;padding:24px 12px;background:#f5f7fa">'
        '<div style="max-width:520px;margin:0 auto;padding:28px 24px;background:#ffffff;'
        'border:1px solid #e2e8f0;border-radius:14px">'
        f'<h1 style="margin:0 0 16px;{_FONT};font-size:21px;line-height:1.3;color:#0b1238">{escape(title)}</h1>'
        f"{body}"
        f'<p style="margin:24px 0 0;padding-top:16px;border-top:1px solid #e2e8f0;{_FONT};'
        f'font-size:12px;color:#64748b">{_FOOTER}</p>'
        "</div></body></html>"
    )
    return MailMessage(to=to, subject=subject, text="\n\n".join(text_parts) + "\n", html=html)
