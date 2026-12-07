# Learner-speech text dataset from YouTube captions

Builds a dataset of **real Indian learners' spoken English**: what they said word for word,
a minimal correction, and the mistake types. It comes from practice calls and mock
interviews on YouTube. Only captions are downloaded, never audio.

```bash
pip install yt-dlp google-genai pydantic   # uses the LLM key from .env (Gemini or Claude)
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
export GEMINI_API_KEY=...        # Google AI Studio
python ml/youtube_text/gemini_transcribe.py --max-minutes 10 URL1 URL2 ...   # or --from-sources 2
python ml/youtube_text/label_utterances.py --source gemini --dry-run
python ml/youtube_text/label_utterances.py --source gemini
```
Set `GEMINI_MODEL` to Google's current Flash model if the default has been retired.

## Rules for using this data
- **Tier A** (Creative Commons): may be used to train models you release.
- **Tier B** (standard YouTube license): **private only**. Use it for test sets and error
  analysis, never for training a released model. `data/` is in `.gitignore`. Keep it that way.
- Captions are auto-generated and can be wrong. Before using the data, hand-check about
  100 random rows and record what % have caption errors and what % have wrong corrections.
