"""Baseline ASR evaluation: Word Error Rate on YOUR recorded test set.

1. Put clips in eval/data/audio/ (wav/mp3/m4a/webm, 3-15 s each).
2. Fill eval/data/manifest.csv:  file,verbatim,corrected,accent_note
   - verbatim  = exactly what was said, mistakes + fillers included  <- ASR target
   - corrected = the grammatical version                             <- later, for grammar-correction eval
3. Run:  python eval/compute_wer.py            (uses WHISPER_MODEL from .env)
         python eval/compute_wer.py --model medium

Save the printed numbers - this is your BASELINE. After fine-tuning Whisper
(Phase 3) you'll re-run this and report "WER went from X% to Y%".
"""
import argparse
import csv
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import jiwer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def normalize(s: str) -> str:
    s = s.lower().replace("’", "'")
    s = re.sub(r"[^a-z0-9' ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", help="Whisper size or path to a fine-tuned CTranslate2 model")
    ap.add_argument("--manifest", default=ROOT / "eval/data/manifest.csv")
    args = ap.parse_args()

    from backend.app import asr, config
    if args.model:
        config.WHISPER_MODEL = args.model
    rows = [r for r in csv.DictReader(open(args.manifest, encoding="utf-8")) if r["file"].strip()]
    audio_dir = Path(args.manifest).parent / "audio"
    rows = [r for r in rows if (audio_dir / r["file"]).exists() or print(f"skip (missing): {r['file']}")]
    if not rows:
        sys.exit("No clips found - add audio to eval/data/audio and rows to manifest.csv")

    refs, hyps, details = [], [], []
    for r in rows:
        hyp = asr.transcribe(str(audio_dir / r["file"]))["text"]
        ref_n, hyp_n = normalize(r["verbatim"]), normalize(hyp)
        refs.append(ref_n)
        hyps.append(hyp_n)
        w = jiwer.wer(ref_n, hyp_n)
        details.append({"file": r["file"], "wer": round(w, 3), "ref": r["verbatim"], "hyp": hyp})
        print(f"{w:6.1%}  {r['file']}\n        ref: {ref_n}\n        hyp: {hyp_n}")

    total_wer, total_cer = jiwer.wer(refs, hyps), jiwer.cer(refs, hyps)
    print(f"\nModel: {config.WHISPER_MODEL}   clips: {len(rows)}")
    print(f"WER: {total_wer:.1%}   CER: {total_cer:.1%}")

    out = ROOT / "eval/results" / f"wer_{Path(str(config.WHISPER_MODEL)).name}_{datetime.now():%Y%m%d_%H%M}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"model": str(config.WHISPER_MODEL), "wer": total_wer,
                               "cer": total_cer, "n": len(rows), "clips": details}, indent=2))
    print(f"Saved {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
