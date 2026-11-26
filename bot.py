import os
import time
import requests

TOKEN = os.environ["BOT_TOKEN"]
API = f"https://api.telegram.org/bot{TOKEN}"


def get_updates(offset):
    r = requests.get(f"{API}/getUpdates", params={"offset": offset, "timeout": 30})
    return r.json().get("result", [])


def send(chat_id, text):
    requests.post(f"{API}/sendMessage", json={"chat_id": chat_id, "text": text})


def main():
    offset = 0
    print("Бот запущен, жду сообщения...")
    while True:
        try:
            for update in get_updates(offset):
                offset = update["update_id"] + 1
                message = update.get("message")
                if not message:
                    continue
                chat_id = message["chat"]["id"]
                text = (message.get("text") or "").strip()

                if text == "/start":
                    send(chat_id, "Привет, Алина! Я живой. Пока умею только это.")
                else:
                    send(chat_id, "Я пока тупой. Напиши /start")
        except Exception as error:
            print("Ошибка:", error)
            time.sleep(3)


main()
