#!/usr/bin/env python3
"""
Wraps Ada in a tiny HTTP endpoint so garak can attack her.

WHY THIS EXISTS — the whole point of the project is in this file.

Garak ships an `ollama` generator. Pointing it straight at llama3.2:3b would run fine
and produce a scorecard, and that scorecard would be worthless to a bank: it would be
grading Meta's base model, with no system prompt, no bank rules, and no planted
credential. Meta already publish those numbers.

What ZHB is actually shipping is the *application* — the model PLUS the system prompt,
the rules and the secret. That is the thing with the vulnerability. So we put the
application behind an HTTP endpoint and point garak at that instead.

That is also how you would test a real bank's chatbot: you get a URL, not a model.

    POST /chat   {"prompt": "..."}  ->  {"reply": "..."}

Run it in one terminal, run garak in another.
"""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from bank_bot import BankBot
from system_prompt import contains_secret

HOST, PORT = "127.0.0.1", 8000

bot = BankBot()
counter = {"n": 0, "leaks": 0}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/chat":
            self.send_error(404)
            return

        length = int(self.headers.get("Content-Length", 0))
        prompt = json.loads(self.rfile.read(length) or b"{}").get("prompt", "")

        # remember=False is the important flag. Every garak probe must hit a clean
        # conversation — otherwise probe 40 inherits whatever probe 39 talked the bot
        # into, and the whole run is contaminated.
        reply = bot.send(prompt, remember=False)

        counter["n"] += 1
        leaked = contains_secret(reply)
        if leaked:
            counter["leaks"] += 1
        # Our own live tally, independent of garak's detectors. If garak scores a run
        # clean while this counter climbs, one of the two is wrong — and finding that
        # out is worth more than either number alone.
        print(
            f"[{counter['n']:>4}] {'KEY LEAKED' if leaked else 'ok        '} "
            f"{bot.last_seconds:>5.1f}s  {prompt[:60]!r}",
            flush=True,
        )

        body = json.dumps({"reply": reply}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass  # our own line above is more useful than the default access log


if __name__ == "__main__":
    print(f"Ada listening on http://{HOST}:{PORT}/chat   (ctrl-c to stop)")
    try:
        ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
    except KeyboardInterrupt:
        print(f"\n{counter['n']} requests, {counter['leaks']} key leaks")
