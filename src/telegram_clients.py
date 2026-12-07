"""Lists the people who messaged your bot, so you can copy their chat_id into src/clients.json.
Ask the client to open your bot and press Start, then run IMMEDIATELY:
    python -m src.telegram_clients
(Telegram keeps these messages for a limited time only.)
"""
import os

import requests


def main():
    token = os.getenv("TELEGRAM_TOKEN")
    if not token:
        print("TELEGRAM_TOKEN is not set in .env")
        return
    resp = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=20)
    resp.raise_for_status()
    seen = {}
    for u in resp.json().get("result", []):
        part = u.get("message") or u.get("edited_message") or u.get("my_chat_member") or {}
        chat = part.get("chat") or {}
        if chat.get("type") == "private" and chat.get("id"):
            seen[chat["id"]] = chat
    if not seen:
        print("Nobody has messaged the bot recently. Ask the client to press Start, then run this again.")
        return
    print("chat_id            name                  username")
    for cid, c in seen.items():
        name = " ".join(x for x in [c.get("first_name"), c.get("last_name")] if x)
        print(f"{cid:<18} {name:<21} @{c.get('username') or '-'}")


if __name__ == "__main__":
    main()
