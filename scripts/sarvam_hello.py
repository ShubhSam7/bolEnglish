"""One Sarvam chat completion, to check the key and the connection.

    python scripts/sarvam_hello.py

Reads SARVAM_API_KEY from the environment (the project's .env is loaded by backend.app.config).
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sarvamai import SarvamAI  # noqa: E402

from backend.app import config  # noqa: E402,F401  (loads .env)

key = os.getenv("SARVAM_API_KEY")
if not key:
    sys.exit("SARVAM_API_KEY is not set: paste your key into .env (SARVAM_API_KEY=...)")

client = SarvamAI(api_subscription_key=key)
resp = client.chat.completions(
    model="sarvam-105b-conversations",
    messages=[{"role": "user", "content": "Say hello in one short sentence."}],
)
print(resp.choices[0].message.content)
