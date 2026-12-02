import json
import os
import urllib.error
import urllib.request

from email.message import EmailMessage
RESEND_API_URL = "https://api.resend.com/emails"

def send_email(message: EmailMessage) -> None:
    """
    Send an EmailMessage through the Resend HTTPS API.

    Required environment variables:
        RESEND_API_KEY
        RESEND_FROM_EMAIL
    """

    api_key = os.getenv("RESEND_API_KEY")
    sender_email = os.getenv("RESEND_FROM_EMAIL")

    if not api_key:
        raise RuntimeError("RESEND_API_KEY is not configured.")

    if not sender_email:
        raise RuntimeError("RESEND_FROM_EMAIL is not configured.")

    recipient = message.get("To")
    subject = message.get("Subject")

    if not recipient or not subject:
        raise ValueError("Email recipient or subject is missing.")

    body = message.get_body(preferencelist=("plain",))

    if body is None:
        raise ValueError("Email message has no plain-text body.")

    email_data = {
        "from": sender_email,
        "to": [recipient],
        "subject": subject,
        "text": body.get_content(),
    }

    payload = json.dumps(email_data).encode("utf-8")

    request = urllib.request.Request(
        RESEND_API_URL,
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "BinLock-Backend/1.0",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            response_body = response.read().decode("utf-8")

            if response.status not in (200, 201):
                raise RuntimeError(
                    f"Resend rejected the email: HTTP {response.status}"
                )

            result = json.loads(response_body)

            if not result.get("id"):
                raise RuntimeError(
                    "Resend did not return an email ID."
                )

    except urllib.error.HTTPError as error:
        error_body = error.read().decode(
            "utf-8",
            errors="replace",
        )

        raise RuntimeError(
            f"Resend API returned HTTP {error.code}: {error_body}"
        ) from error

    except urllib.error.URLError as error:
        raise RuntimeError(
            f"Could not connect to Resend: {error.reason}"
        ) from error
