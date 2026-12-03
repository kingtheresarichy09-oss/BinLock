import json
import os
import urllib.error
import urllib.request

from email.message import EmailMessage
from email.utils import getaddresses


BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"


def send_email(message: EmailMessage) -> None:
    """
    Send an EmailMessage through the Brevo Transactional Email API.

    Required environment variables:
        BREVO_API_KEY
        BREVO_FROM_EMAIL

    Optional environment variable:
        BREVO_FROM_NAME
    """

    api_key = os.getenv("BREVO_API_KEY")
    sender_email = os.getenv("BREVO_FROM_EMAIL")
    sender_name = os.getenv("BREVO_FROM_NAME", "BinLock")

    if not api_key:
        raise RuntimeError("BREVO_API_KEY is not configured.")

    if not sender_email:
        raise RuntimeError("BREVO_FROM_EMAIL is not configured.")

    recipient_header = message.get("To")
    subject = message.get("Subject")

    if not recipient_header or not subject:
        raise ValueError("Email recipient or subject is missing.")

    recipients = [
        {"email": address}
        for _, address in getaddresses([recipient_header])
        if address
    ]

    if not recipients:
        raise ValueError("No valid email recipient was found.")

    email_data = {
        "sender": {
            "name": sender_name,
            "email": sender_email,
        },
        "to": recipients,
        "subject": str(subject),
    }

    plain_body = None
    html_body = None

    if message.is_multipart():
        plain_part = message.get_body(preferencelist=("plain",))
        html_part = message.get_body(preferencelist=("html",))

        if plain_part is not None:
            plain_body = plain_part.get_content()

        if html_part is not None:
            html_body = html_part.get_content()

    elif message.get_content_type() == "text/html":
        html_body = message.get_content()

    elif message.get_content_type() == "text/plain":
        plain_body = message.get_content()

    if plain_body:
        email_data["textContent"] = plain_body

    if html_body:
        email_data["htmlContent"] = html_body

    if not plain_body and not html_body:
        raise ValueError("Email message has no plain-text or HTML body.")

    payload = json.dumps(email_data).encode("utf-8")

    request = urllib.request.Request(
        BREVO_API_URL,
        data=payload,
        headers={
            "api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "BinLock-Backend/1.0",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            response_body = response.read().decode(
                "utf-8",
                errors="replace",
            )

            if response.status not in (200, 201, 202):
                raise RuntimeError(
                    f"Brevo rejected the email: HTTP {response.status}"
                )

            result = json.loads(response_body)

            if not result.get("messageId"):
                raise RuntimeError(
                    "Brevo did not return an email message ID."
                )

    except urllib.error.HTTPError as error:
        error_body = error.read().decode(
            "utf-8",
            errors="replace",
        )

        raise RuntimeError(
            f"Brevo API returned HTTP {error.code}: {error_body}"
        ) from error

    except urllib.error.URLError as error:
        raise RuntimeError(
            f"Could not connect to Brevo: {error.reason}"
        ) from error
