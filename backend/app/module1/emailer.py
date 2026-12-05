"""Emails: verification, password reset and invitations, in English or Urdu (Module 1, steps 5, 7, 10).

Without a Gmail app password in .env, every email is saved to data/outbox/ (open it with Notepad) and printed in the Start
window, so the whole flow works on a laptop with no email account. With EMAIL_HOST_USER and
EMAIL_HOST_PASSWORD set, emails go out through Gmail (SMTP with STARTTLS).
Sending runs in a background thread, so a slow mail server never slows down a page.
"""
from __future__ import annotations

import datetime as dt
import re
import smtplib
import threading
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path

from ..config import settings

OUTBOX = Path(settings.data_dir) / "outbox"

TEMPLATES = {
    "verify": {
        "en": ("Confirm your email for StartupGauge",
               "Hello {name},\n\nPlease confirm your email address to finish creating your StartupGauge account:\n\n{link}\n\n"
               "This link works for {days} days. If you did not sign up, you can ignore this email."),
        "ur": ("اسٹارٹ اپ گیج کے لیے اپنی ای میل کی تصدیق کریں",
               "السلام علیکم {name}،\n\nاپنا اسٹارٹ اپ گیج اکاؤنٹ مکمل کرنے کے لیے اپنی ای میل کی تصدیق کریں:\n\n{link}\n\n"
               "یہ لنک {days} دن تک کام کرے گا۔ اگر آپ نے اکاؤنٹ نہیں بنایا تو یہ ای میل نظر انداز کر دیں۔"),
    },
    "reset": {
        "en": ("Reset your StartupGauge password",
               "Hello {name},\n\nSomeone asked to reset the password of your StartupGauge account. To choose a new password, open:\n\n{link}\n\n"
               "This link works for {minutes} minutes and only once. If it was not you, ignore this email; your password stays the same."),
        "ur": ("اپنا اسٹارٹ اپ گیج پاس ورڈ دوبارہ بنائیں",
               "السلام علیکم {name}،\n\nآپ کے اسٹارٹ اپ گیج اکاؤنٹ کا پاس ورڈ دوبارہ بنانے کی درخواست آئی ہے۔ نیا پاس ورڈ چننے کے لیے یہ لنک کھولیں:\n\n{link}\n\n"
               "یہ لنک {minutes} منٹ تک اور صرف ایک بار کام کرے گا۔ اگر یہ آپ نے نہیں کیا تو یہ ای میل نظر انداز کر دیں۔"),
    },
    "invite": {
        "en": ("{inviter} invited you to {workspace} on StartupGauge",
               "Hello,\n\n{inviter} invited you to join the workspace \"{workspace}\" on StartupGauge as {role}.\n\n"
               "Open this link to accept:\n\n{link}\n\nThe invite works once and expires in {days} days."),
        "ur": ("{inviter} نے آپ کو اسٹارٹ اپ گیج پر {workspace} میں شامل ہونے کی دعوت دی ہے",
               "السلام علیکم،\n\n{inviter} نے آپ کو اسٹارٹ اپ گیج پر ورک اسپیس \"{workspace}\" میں {role} کے طور پر شامل ہونے کی دعوت دی ہے۔\n\n"
               "قبول کرنے کے لیے یہ لنک کھولیں:\n\n{link}\n\nیہ دعوت ایک بار کام کرے گی اور {days} دن بعد ختم ہو جائے گی۔"),
    },
}
ROLE_UR = {"admin": "ایڈمن", "member": "رکن"}
FOOTER = {"en": "\n\nStartupGauge gives guidance, not legal advice.\nStartupGauge, FYP Group 17, COMSATS University Islamabad",
          "ur": "\n\nاسٹارٹ اپ گیج رہنمائی دیتا ہے، قانونی مشورہ نہیں۔\nاسٹارٹ اپ گیج، ایف وائی پی گروپ 17، کامسیٹس یونیورسٹی اسلام آباد"}


def base_url() -> str:
    return f"http://{settings.public_host}:{settings.port}"


def link(page: str, token: str) -> str:
    """Links open the React app (hash routing), for example http://localhost:8000/#/verify/<token>."""
    return f"{base_url()}/#/{page}/{token}"


def _sender() -> str:
    addr = settings.email_host_user or f"no-reply@{settings.public_host}"
    return formataddr((settings.email_from_name, addr))


def render(kind: str, lang: str, **values) -> tuple[str, str]:
    lang = lang if lang in ("en", "ur") else "en"
    subject, body = TEMPLATES[kind][lang]
    if lang == "ur" and "role" in values:
        values["role"] = ROLE_UR.get(values["role"], values["role"])
    return subject.format(**values), body.format(**values) + FOOTER[lang]


def _deliver(to: str, subject: str, body: str) -> None:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = _sender(), to, subject
    msg.set_content(body)
    msg.add_alternative(_html(subject, body), subtype="html")
    if settings.email_host_user and settings.email_host_password:
        try:
            with smtplib.SMTP(settings.email_host, settings.email_port, timeout=20) as s:
                s.starttls()
                s.login(settings.email_host_user, settings.email_host_password.replace(" ", ""))   # app passwords are shown with spaces
                s.send_message(msg)
            return
        except Exception as e:  # noqa: BLE001  - fall back to the outbox, never lose the email
            print(f"Email could not be sent through {settings.email_host} ({type(e).__name__}); saved to the outbox.")
    OUTBOX.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^a-z0-9]+", "_", to.lower())[:60]
    name = f"{dt.datetime.now():%Y%m%d_%H%M%S_%f}_{safe}.txt"
    (OUTBOX / name).write_text(f"From: {msg['From']}\nTo: {to}\nSubject: {subject}\n\n{body}\n", encoding="utf-8")
    text = f"\n----- EMAIL to {to} (saved in data/outbox/{name}) -----\n{subject}\n\n{body}\n-----\n"
    try:
        print(text)
    except UnicodeEncodeError:             # a Windows window that cannot show Urdu letters
        print(f"\n----- EMAIL to {to} saved in data/outbox/{name} (open it with Notepad) -----\n")


def _html(subject: str, body: str) -> str:
    """Short branded email: StartupGauge header, the text, the link as a button. Urdu reads right to left."""
    import html as h
    rtl = any("\u0600" <= ch <= "\u06ff" for ch in body)
    parts = []
    for para in body.split("\n\n"):
        p = h.escape(para).replace("\n", "<br>")
        if para.startswith("http"):
            p = (f'<a href="{h.escape(para)}" style="display:inline-block;background:#11998b;color:#fff;'
                 f'padding:10px 18px;border-radius:8px;text-decoration:none;font-weight:bold">'
                 f'{"لنک کھولیں" if rtl else "Open the link"}</a><br><span style="font-size:12px;color:#5a667c">{h.escape(para)}</span>')
        parts.append(f"<p>{p}</p>")
    return (f'<div dir="{"rtl" if rtl else "ltr"}" style="font-family:Arial,sans-serif;max-width:560px;margin:auto;'
            f'border:1px solid #dfe4ec;border-radius:12px;overflow:hidden">'
            f'<div style="background:#14284b;color:#fff;padding:14px 20px;font-size:18px;font-weight:bold">'
            f'Startup<span style="color:#3cc4b4">Gauge</span></div>'
            f'<div style="padding:8px 20px 16px;color:#1b2638;font-size:14px;line-height:1.6">{"".join(parts)}</div></div>')


def send(kind: str, to: str, lang: str = "en", wait: bool = False, **values) -> None:
    subject, body = render(kind, lang, **values)
    t = threading.Thread(target=_deliver, args=(to, subject, body), daemon=True)
    t.start()
    if wait:
        t.join(25)


def latest_link(to: str, page: str) -> str | None:
    """For automated tests on this computer: the newest link of one kind sent to an address."""
    if not OUTBOX.exists():
        return None
    safe = re.sub(r"[^a-z0-9]+", "_", to.lower())[:60]
    for f in sorted(OUTBOX.glob(f"*_{safe}.txt"), reverse=True):
        m = re.search(rf"/#/{page}/([A-Za-z0-9_\-.]+)", f.read_text(encoding="utf-8", errors="ignore"))
        if m:
            return m.group(1)
    return None
