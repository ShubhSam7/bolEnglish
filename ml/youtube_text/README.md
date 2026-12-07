# Learner-speech text dataset from YouTube captions

Builds a dataset of **real Indian learners' spoken English**: what they said word for word,
a minimal correction, and the mistake types. It comes from practice calls and mock
interviews on YouTube. Only captions are downloaded, never audio.

```bash
pip install yt-dlp anthropic pydantic
python ml/youtube_text/fetch_subs.py --limit 3            # 1. captions + metadata (run on your laptop)
python ml/youtube_text/label_with_claude.py --dry-run     # 2a. check windows + cost estimate
python ml/youtube_text/label_with_claude.py --max-videos 5   # 2b. small paid test, then read the output!
python ml/youtube_text/label_with_claude.py               # 2c. full run (resumable)
```

## Rules for using this data
- **Tier A** (Creative Commons): may be used to train models you release.
- **Tier B** (standard YouTube license): **private only**. Use it for test sets and error
  analysis, never for training a released model. `data/` is in `.gitignore`. Keep it that way.
- Captions are auto-generated and can be wrong. Before using the data, hand-check about
  100 random rows and record what % have caption errors and what % have wrong corrections.
