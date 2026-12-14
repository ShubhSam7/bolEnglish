"""R12: Gemini as the call's reply model. Does it speak its reasoning, or run out of tokens mid-sentence?

    python .claude/research/scripts/gemini_reply_check.py [RUNS]

Same system prompt and mid-call context as a real call (R11 run 6 leaked "Thinking Process: 1. **Analyze…**"
at this point). For each config (thinking level x max output tokens) counts replies that contain reasoning
text and replies cut off by the token cap (finish_reason MAX_TOKENS; thinking counts toward the cap).
"""
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from backend.app import config, tutor  # noqa: E402
from backend.call.bot import GREETING  # noqa: E402

RUNS = int(sys.argv[1]) if len(sys.argv) > 1 else 15
STREAM = "--stream" in sys.argv          # stream like Pipecat does; counts empty replies too
CONFIGS = ([("low", 400), ("minimal", 400)] if STREAM
           else [("low", 150), ("low", 400), ("minimal", 150), ("minimal", 400)])
LEAK = re.compile(r"thinking process|\*\*analy|^\s*\d+\.\s+\*\*|^\s*#+\s|identify (the )?errors|constraint \d",
                  re.I | re.M)

HISTORY = {"days": 30, "calls": 1, "sentences": 4, "mistakes_total": 2, "patterns": [
    {"original": "Since two years I am working", "corrected": "I have been working for two years",
     "type": "preposition", "rule": "for + duration, not since", "count": 1, "calls": 1, "recent": 1,
     "earlier": 0, "trend": "new"}]}
MISTAKES = [{"original": "Two years I am working in Bengaluru", "corrected": "I have been working in Bengaluru "
             "for two years", "type": "preposition", "rule": "for + duration, not since", "count": 1}]
TURNS = [("user", GREETING),
         ("model", "Hey Test, great to connect with you today. How is everything going with the new project deadline?"),
         ("user", "Two years I am working in Bengaluru as a developer."),
         ("model", "Oh, you have been working in Bengaluru as a developer for two years? How do you like the city?"),
         ("user", "Three months I am learning English for my job.")]


def main() -> None:
    from google import genai
    from google.genai import types
    client = genai.Client()
    system = (tutor.reply_prompt("office", "intermediate") + "\nThe learner's name is Test."
              + tutor.history_section(HISTORY) + tutor.mistakes_section(MISTAKES))
    contents = [types.Content(role=r, parts=[types.Part(text=t)]) for r, t in TURNS]
    for level, cap in CONFIGS:
        leaks = cut = errors = empty = 0
        thoughts = []
        for i in range(RUNS):
            cfg = types.GenerateContentConfig(
                system_instruction=system, temperature=0.7, max_output_tokens=cap,
                thinking_config=types.ThinkingConfig(thinking_level=level))
            try:
                if STREAM:
                    text, reason, r = "", "?", None
                    for ch in client.models.generate_content_stream(
                            model=config.GEMINI_CALL_MODEL, contents=contents, config=cfg):
                        text += ch.text or ""
                        if ch.candidates and ch.candidates[0].finish_reason:
                            reason = str(ch.candidates[0].finish_reason)
                        r = ch
                    text = text.strip()
                else:
                    r = client.models.generate_content(model=config.GEMINI_CALL_MODEL, contents=contents, config=cfg)
                    text = (r.text or "").strip()
                    reason = str(r.candidates[0].finish_reason) if r.candidates else "?"
            except Exception as e:  # noqa: BLE001
                errors += 1
                print(f"{level:7} {cap} run{i} ERROR {str(e)[:90]}")
                time.sleep(5)
                continue
            empty += not text
            leak, trunc = bool(LEAK.search(text)), "MAX_TOKENS" in reason
            leaks += leak
            cut += trunc
            thoughts.append((r.usage_metadata.thoughts_token_count or 0) if r.usage_metadata else 0)
            tag = "LEAK" if leak else "CUT " if trunc else "EMPT" if not text else "ok  "
            print(f"{level:7} {cap} run{i} {tag} think={thoughts[-1]:<4}| {text[:110]!r}")
            time.sleep(2)                       # stay under the free tier's per-minute limit
        n = RUNS - errors
        avg = sum(thoughts) / len(thoughts) if thoughts else 0
        print(f"=> {config.GEMINI_CALL_MODEL} thinking={level} max_tokens={cap}: leaks {leaks}/{n}, "
              f"cut off {cut}/{n}, empty {empty}/{n}, errors {errors}, avg thinking tokens {avg:.0f}"
              f"{' (streamed)' if STREAM else ''}\n", flush=True)


if __name__ == "__main__":
    main()
