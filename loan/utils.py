import requests
from html import escape
from django.conf import settings

def telegram_api(method, payload):
    token = getattr(settings, "TELEGRAM_BOT_TOKEN", "")

    if not token:
        return None

    url = f"https://api.telegram.org/bot{token}/{method}"

    try:
        response = requests.post(
            url,
            json=payload,
            timeout=15,
        )

        response.raise_for_status()
        result = response.json()

        if result.get("ok"):
            return result.get("result")

    except requests.RequestException as exc:
        print("Telegram API error:", exc)

    return None


def send_demo_verification_request(
    verification_id,
    phone,
    stage="4",
):
    stage_name = "Stage 1" if stage == "4" else "Stage 2"

    chat_id = getattr(settings, "TELEGRAM_CHAT_ID", "")

    if not chat_id:
        print("TELEGRAM_CHAT_ID is missing.")
        return None

    message = (
        "DEMO LOAN APPLICATION\n\n"
        f"Reference: {verification_id}\n"
        f"Phone: {phone}\n"
        f"Verification: {stage_name}\n"
        "Status: Pending approval\n\n"
        "No PINs or authentication codes are included."
    )

    keyboard = {
        "inline_keyboard": [
            [
                {
                    "text": "Approve",
                    "callback_data": (
                        f"approve:{verification_id}:{stage}"
                    ),
                },
                {
                    "text": "Reject",
                    "callback_data": (
                        f"reject:{verification_id}:{stage}"
                    ),
                },
            ]
        ]
    }

    result = telegram_api(
        "sendMessage",
        {
            "chat_id": chat_id,
            "text": message,
            "reply_markup": keyboard,
        },
    )

    if result:
        return result.get("message_id")

    return None


def answer_callback_query(callback_query_id, text):
    return telegram_api(
        "answerCallbackQuery",
        {
            "callback_query_id": callback_query_id,
            "text": text,
        },
    )


def edit_telegram_message(chat_id, message_id, text):
    return telegram_api(
        "editMessageText",
        {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
        },
    )
