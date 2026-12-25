"""Add-on 3: sends a repair to your phone with Accept and Reject buttons.

  python -m payanam.telegram_bot --find-chat   shows your chat id after you message the bot
  python -m payanam.telegram_bot               runs beside the web API

Only the chat in TELEGRAM_CHAT_ID can answer. The bot talks to our own web API,
so the same checks apply as in the browser. No agent can use it.
"""
import argparse
import json
import time
import urllib.error
import urllib.request

from .config import setting

API = "http://127.0.0.1:8000/api"


def http(url: str, body: dict | None = None, timeout: int = 20) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", "User-Agent": "travel-planner"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            return json.load(reply)
    except urllib.error.HTTPError as error:
        try:
            said = json.load(error)
        except ValueError:
            said = {}
        raise RuntimeError(str(said.get("detail") or said.get("description") or f"HTTP {error.code}")) from None
    except OSError as error:  # never show the URL: it contains the bot token
        raise RuntimeError(f"no connection ({type(error).__name__})") from None


class Bot:
    def __init__(self, token: str, chat_id: str, send=http):
        self.base, self.chat, self.http = f"https://api.telegram.org/bot{token}", str(chat_id), send
        self.told: set[tuple[str, int]] = set()
        self.offset = 0

    def announce(self) -> None:
        """Tell the user about each repair that is waiting for an answer."""
        for run_id in [r["id"] for r in self.http(f"{API}/waiting-repairs")]:
            view = self.http(f"{API}/runs/{run_id}")
            waiting = view.get("waiting_for") or {}
            if waiting.get("type") != "approve_repair" or (run_id, waiting["option"]) in self.told:
                continue
            option = waiting["option"]
            self.http(f"{self.base}/sendMessage", {
                "chat_id": self.chat, "text": describe(view["state"], option),
                "reply_markup": {"inline_keyboard": [[
                    {"text": "Accept", "callback_data": f"accept:{run_id}:{option}"},
                    {"text": "Reject", "callback_data": f"reject:{run_id}:{option}"}]]}})
            self.told.add((run_id, option))

    def listen(self, wait: int = 10) -> None:
        reply = self.http(f"{self.base}/getUpdates", {"offset": self.offset, "timeout": wait,
                                                      "allowed_updates": ["callback_query"]}, timeout=wait + 10)
        for update in reply["result"]:
            self.offset = update["update_id"] + 1
            press = update.get("callback_query")
            if press:
                self.http(f"{self.base}/answerCallbackQuery", {"callback_query_id": press["id"], "text": self.pressed(press)[:200]})

    def pressed(self, press: dict) -> str:
        if str(press.get("message", {}).get("chat", {}).get("id")) != self.chat:
            return "This chat may not decide."
        try:
            action, run_id, option = press.get("data", "").split(":")
            if action not in ("accept", "reject") or not run_id.isalnum():
                raise ValueError
            self.http(f"{API}/repairs/{run_id}/reply", {"action": action, "option": int(option)})
        except ValueError:
            return "I did not understand that button."
        except RuntimeError as error:
            return str(error)
        return "Accepted. Your trip is updated." if action == "accept" else "Rejected. Looking for the next option."


def describe(state: dict, option: int) -> str:
    best = state["valid"][option]
    fixes = "\n".join(f"- {o['description']}" for o in best["offers"] if o["changes"]) or "- No change needed"
    return (f"Payanam: {state['event']['reason']}\n\nProposed fix:\n{fixes}\n\nNew total: ₹{best['cost']:,.0f} "
            f"({best['cost_delta']:+,.0f})\nPrices and times are simulated.")[:4096]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--find-chat", action="store_true")
    args = p.parse_args()
    token, chat = setting("TELEGRAM_BOT_TOKEN"), setting("TELEGRAM_CHAT_ID")
    if not token:
        raise SystemExit("Add TELEGRAM_BOT_TOKEN to .env first. Make one with @BotFather in Telegram.")
    if args.find_chat:
        updates = http(f"https://api.telegram.org/bot{token}/getUpdates", {"timeout": 0})["result"]
        ids = {str(u["message"]["chat"]["id"]) for u in updates if "message" in u}
        print("\n".join(f"TELEGRAM_CHAT_ID={i}" for i in ids) or "Send your bot any message, then run this again.")
        return
    if not chat:
        raise SystemExit("Add TELEGRAM_CHAT_ID to .env. Find it with --find-chat.")
    bot = Bot(token, chat)
    print("Waiting for repairs. Press Ctrl+C to stop.")
    while True:
        try:
            bot.announce()
            bot.listen()
        except RuntimeError as error:
            print("Trying again soon:", error)
            time.sleep(5)


if __name__ == "__main__":
    main()
