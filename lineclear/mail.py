"""Email through Gmail, which is free. Off until MAIL_USER and MAIL_PASSWORD are set."""

import smtplib
from email.message import EmailMessage


def send(user: str, password: str, to: str, subject: str, text: str) -> None:
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = f"Homeward <{user}>", to, subject
    message.set_content(text)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=15) as line:
        line.login(user, password)
        line.send_message(message)
