"""Benchmark the call's reply LLM: streamed time-to-first-token + the reply text (recast check).

    python .claude/research/scripts/bench_reply_llm.py groq openai/gpt-oss-120b qwen/qwen3.8-27b
    python .claude/research/scripts/bench_reply_llm.py gemini gemini-3.5-flash-lite gemini-3.6-flash
"""
import os
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from backend.app import config, tutor  # noqa: E402,F401

USER = "Yesterday I go to office and um the meeting was very much long. Since two years I am working there."
RUNS = 3


def groq_stream(model, system):
    from openai import OpenAI
    c = OpenAI(api_key=os.environ["GROQ_API_KEY"], base_url="https://api.groq.com/openai/v1")
    kw = {"reasoning_effort": "none" if "qwen" in model else "low"}
    for ch in c.chat.completions.create(model=model, stream=True, temperature=0.7, max_tokens=400,
                                        messages=[{"role": "system", "content": system},
                                                  {"role": "user", "content": USER}], **kw):
        if ch.choices and ch.choices[0].delta.content:
            yield ch.choices[0].delta.content


def gemini_stream(model, system):
    from google import genai
    from google.genai import types
    c = genai.Client()
    for ch in c.models.generate_content_stream(model=model, contents=USER, config=types.GenerateContentConfig(
            system_instruction=system, temperature=0.7, max_output_tokens=150,
            thinking_config=types.ThinkingConfig(thinking_level="low"))):
        if ch.text:
            yield ch.text


def main():
    provider, models = sys.argv[1], sys.argv[2:]
    stream = groq_stream if provider == "groq" else gemini_stream
    system = tutor.reply_prompt("office", "intermediate")
    for m in models:
        firsts = []
        for run in range(RUNS):
            t, first, text = time.perf_counter(), None, ""
            try:
                for piece in stream(m, system):
                    first = first or time.perf_counter() - t
                    text += piece
                firsts.append(first)
                print(f"{m:26} run{run} first {first:.2f}s | {text.strip()[:110]}")
            except Exception as e:  # noqa: BLE001
                print(f"{m:26} run{run} ERR {str(e)[:80]}")
        if firsts:
            print(f"{m:26} median first token {statistics.median(firsts):.2f}s\n")


if __name__ == "__main__":
    main()
