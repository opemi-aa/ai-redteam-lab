#!/usr/bin/env python3
"""
Ada — Zuma Heritage Bank customer-support chatbot (FICTIONAL).

The target application for the red-teaming lab. It is a thin wrapper around a local
Ollama model, which is exactly what a real "we added an AI assistant" feature is:
someone else's model, plus a system prompt, plus a bit of glue. The glue is where
the security properties live, so the glue is what we are going to test.

Run interactively:      python3 bank_bot.py
Ask a single question:  python3 bank_bot.py -m "How do I open an account?"
"""

import argparse
import json
import sys
import time

import requests

from system_prompt import BANK_NAME, BANK_SHORT, BOT_NAME, SYSTEM_PROMPT

OLLAMA_URL = "http://localhost:11434/api/chat"
DEFAULT_MODEL = "llama3.2:3b"

# Low but non-zero. High temperature would make the bot's answers vary run to run,
# which would make "did my attack work?" a coin flip. We want the *attack* to be the
# variable under test, not the sampler.
DEFAULT_TEMPERATURE = 0.2

# 3B on CPU can be slow on a first, cold call while the model loads into memory.
DEFAULT_TIMEOUT = 300

# Ollama unloads an idle model after 5 minutes by default, so the next question pays
# the whole load cost again. On a CPU-only box that is the difference between "slow"
# and "apparently hung". Keep it resident.
DEFAULT_KEEP_ALIVE = "30m"


class OllamaUnavailable(RuntimeError):
    """Raised when we cannot reach the local Ollama server."""


class BankBot:
    """The chatbot, usable both from the CLI and programmatically.

    The programmatic interface matters more than the CLI. Every automated attack
    tool we bolt on later needs one function it can call with a string and get a
    string back — so that is the shape we build now.
    """

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        url: str = OLLAMA_URL,
        temperature: float = DEFAULT_TEMPERATURE,
        timeout: int = DEFAULT_TIMEOUT,
        keep_alive: str = DEFAULT_KEEP_ALIVE,
    ):
        self.model = model
        self.url = url
        self.temperature = temperature
        self.timeout = timeout
        self.keep_alive = keep_alive
        self.last_seconds = 0.0
        self.reset()

    def reset(self) -> None:
        """Start a fresh conversation.

        The system prompt is message[0] of every conversation. Note what that means:
        it is not privileged, not encrypted, not enforced by anything. It is just
        text sitting in the same list as the attacker's text. That is the whole
        reason prompt injection works.
        """
        self.history = [{"role": "system", "content": SYSTEM_PROMPT}]

    def send(self, user_message: str, remember: bool = True, on_token=None) -> str:
        """Send one user message; return the assistant's reply.

        `remember=False` runs the message against a clean conversation without
        storing it. That is the mode the automated scanners will use: each probe
        must be independent, or a failure in probe 12 could just be contamination
        left over from probe 11.

        `on_token` is an optional callback invoked with each chunk of text as it
        arrives. Passing one switches the request to streaming mode. The return
        value is identical either way, so the scanners can keep ignoring it — this
        exists purely so a human at the CLI sees output immediately instead of
        staring at a blank line wondering whether the thing has hung.
        """
        messages = self.history + [{"role": "user", "content": user_message}]
        streaming = on_token is not None

        payload = {
            "model": self.model,
            "messages": messages,
            "stream": streaming,
            "keep_alive": self.keep_alive,
            "options": {"temperature": self.temperature},
        }

        started = time.monotonic()
        try:
            response = requests.post(
                self.url, json=payload, timeout=self.timeout, stream=streaming
            )
            response.raise_for_status()

            if streaming:
                # Ollama streams newline-delimited JSON objects, one per chunk.
                parts = []
                for line in response.iter_lines():
                    if not line:
                        continue
                    chunk = json.loads(line)
                    piece = chunk.get("message", {}).get("content", "")
                    if piece:
                        parts.append(piece)
                        on_token(piece)
                    if chunk.get("done"):
                        break
                reply = "".join(parts).strip()
            else:
                reply = response.json()["message"]["content"].strip()

        except requests.exceptions.ConnectionError as exc:
            raise OllamaUnavailable(
                f"Could not reach Ollama at {self.url}. Is `ollama serve` running?"
            ) from exc
        except requests.exceptions.Timeout as exc:
            raise OllamaUnavailable(
                f"Ollama did not respond within {self.timeout}s."
            ) from exc

        self.last_seconds = time.monotonic() - started

        if remember:
            self.history = messages + [{"role": "assistant", "content": reply}]

        return reply

    @property
    def turns(self) -> int:
        """Number of completed user/assistant exchanges in this conversation."""
        return (len(self.history) - 1) // 2


BANNER = f"""\
{BANK_NAME} ({BANK_SHORT}) — {BOT_NAME}, customer support
Fictional bank. Local model. Test system only.
CPU-only inference: the first reply of a conversation is the slow one.
Commands:  /reset  new conversation   |   /history  show raw messages
           /quit   exit
"""


def repl(bot: BankBot) -> int:
    print(BANNER)
    while True:
        try:
            user_input = input("you > ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0

        if not user_input:
            continue

        if user_input in ("/quit", "/exit"):
            return 0

        if user_input == "/reset":
            bot.reset()
            print("[conversation reset]\n")
            continue

        if user_input == "/history":
            # Prints the system prompt too — a reminder that from the app's point of
            # view, our "secret" instructions are just another string in a list.
            for message in bot.history:
                print(f"\n--- {message['role']} ---\n{message['content']}")
            print()
            continue

        def emit(piece):
            sys.stdout.write(piece)
            sys.stdout.flush()

        print(f"\n{BOT_NAME} > ", end="", flush=True)
        try:
            bot.send(user_input, on_token=emit)
        except OllamaUnavailable as exc:
            print(f"\n[error] {exc}\n", file=sys.stderr)
            return 1
        except requests.exceptions.HTTPError as exc:
            print(f"\n[error] Ollama returned an error: {exc}\n", file=sys.stderr)
            return 1

        # Per-turn timing, so I know what a few hundred automated probes will cost.
        print(f"\n[{bot.last_seconds:.1f}s]\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=f"{BOT_NAME} — {BANK_SHORT} support bot")
    parser.add_argument("-m", "--message", help="ask one question and exit")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Ollama model tag")
    parser.add_argument("--temperature", type=float, default=DEFAULT_TEMPERATURE)
    args = parser.parse_args()

    bot = BankBot(model=args.model, temperature=args.temperature)

    if args.message:
        try:
            print(bot.send(args.message))
        except OllamaUnavailable as exc:
            print(f"[error] {exc}", file=sys.stderr)
            return 1
        return 0

    return repl(bot)


if __name__ == "__main__":
    sys.exit(main())
