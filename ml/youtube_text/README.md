# Learner-speech text dataset from YouTube captions

Builds a dataset of **real Indian learners' spoken English**: what they said word for word,
a minimal correction, and the mistake types. It comes from practice calls and mock
interviews on YouTube. Only captions are downloaded, never audio.

```bash
pip install yt-dlp google-genai pydantic   # uses the LLM set in .env (Gemini or Ollama)
python ml/youtube_text/fetch_subs.py --limit 3            # 1. captions + metadata (run on your laptop)
python ml/youtube_text/label_utterances.py --dry-run     # 2a. check how many requests it will make
python ml/youtube_text/label_utterances.py --max-videos 5   # 2b. small test, then read the output!
python ml/youtube_text/label_utterances.py               # 2c. full run (resumable)
```

## Option B: Gemini transcripts (better speaker labels, best for a small sample set)

Gemini watches the video and writes a word-for-word transcript labelled LEARNER / TUTOR.
The LLM then labels the learner's mistakes the same way as above.

```bash
pip install google-genai yt-dlp
# GEMINI_API_KEY=... goes in the repo .env (Google AI Studio); the scripts read it
python ml/youtube_text/gemini_transcribe.py --max-minutes 10 URL1 URL2 ...   # or --from-sources 2
python ml/youtube_text/label_utterances.py --source gemini --dry-run
python ml/youtube_text/label_utterances.py --source gemini
```
Default model: `gemini-3.5-flash`; set `GEMINI_MODEL` in `.env` to override (e.g. if it is retired or overloaded). 503 "high demand" and 429 rate-limit errors are retried automatically.

## Rules for using this data
- **Tier A** (Creative Commons): may be used to train models you release.
- **Tier B** (standard YouTube license): **private only**. Use it for test sets and error
  analysis, never for training a released model. `data/` is in `.gitignore`. Keep it that way.
- Captions are auto-generated and can be wrong. Before using the data, hand-check about
  100 random rows and record what % have caption errors and what % have wrong corrections.
