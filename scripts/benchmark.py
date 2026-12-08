"""Measures transcription speed and saves the texts, to compare settings.

Run from the project root, with the virtualenv active:

    python scripts/benchmark.py ../samples --label defaults
    python scripts/benchmark.py ../samples --label turbo --set WHISPER_MODEL=turbo \
        --compare benchmarks/defaults.json

Every option of app/config.py can be overridden with --set KEY=VALUE, so the
benchmark runs exactly the code path the bot uses. Results go to
benchmarks/<label>.json (speed and text per file).
"""

import argparse
import difflib
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)  # so that .env is found
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "unused-by-benchmark")

from app.config import Config, settings  # noqa: E402
from app.services.whisper import (load_audio, load_model,  # noqa: E402
                                  transcribe_sync)
from app.utils.text import build_text  # noqa: E402

AUDIO_SUFFIXES = {".ogg", ".oga", ".opus", ".mp3", ".m4a", ".wav"}


def collect_files(paths: list[str]) -> list[Path]:
    files = []
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            files += sorted(p for p in path.iterdir() if p.suffix in AUDIO_SUFFIXES)
        else:
            files.append(path)
    if not files:
        sys.exit("No audio file found.")
    return files


def build_config(overrides: list[str]) -> Config:
    values = settings.model_dump()
    for item in overrides:
        key, _, value = item.partition("=")
        if key not in values:
            sys.exit(f"Unknown setting: {key}")
        try:
            values[key] = json.loads(value)  # numbers, booleans, lists
        except ValueError:
            values[key] = value  # plain text, such as a model name
    return Config(**values)


def words(text: str) -> list[str]:
    return re.findall(r"[\w'’-]+", text.lower())


def similarity(a: str, b: str) -> float:
    """Share of words in common, in order (1.0 = same words)."""
    return difflib.SequenceMatcher(None, words(a), words(b), autojunk=False).ratio()


def word_diff(reference: str, candidate: str) -> list[str]:
    """Human-readable list of the word-level differences."""
    ref, cand = words(reference), words(candidate)
    matcher = difflib.SequenceMatcher(None, ref, cand, autojunk=False)
    changes = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        before = " ".join(ref[i1:i2]) or "∅"
        after = " ".join(cand[j1:j2]) or "∅"
        changes.append(f"{before} → {after}")
    return changes


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("paths", nargs="+", help="audio files or folders")
    parser.add_argument("--label", default="run", help="name of this run")
    parser.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    parser.add_argument("--compare", help="result file of a previous run")
    parser.add_argument("--show-diff", action="store_true", help="list differences")
    args = parser.parse_args()

    cfg = build_config(args.set)
    files = collect_files(args.paths)
    reference = {}
    if args.compare:
        previous = json.loads(Path(args.compare).read_text())
        reference = {r["file"]: r for r in previous["results"]}

    started = time.perf_counter()
    model = load_model(cfg)
    load_s = time.perf_counter() - started

    # Warm-up: the first transcription pays one-off initialisation costs
    transcribe_sync(load_audio(files[0].read_bytes())[: 16000 * 5], model, cfg)

    results = []
    header = f"{'file':38s} {'audio':>7s} {'time':>7s} {'x real':>7s}"
    if reference:
        header += f" {'vs ref':>7s} {'same words':>10s}"
    print(f"\n[{args.label}] model loaded in {load_s:.1f}s\n{header}")
    for path in files:
        data = path.read_bytes()
        started = time.perf_counter()
        audio = load_audio(data)
        result = transcribe_sync(audio, model, cfg)
        total = time.perf_counter() - started
        text = build_text(result.segments)
        row = {
            "file": path.name,
            "audio_s": round(result.audio_duration, 2),
            "speech_s": round(result.speech_duration, 2),
            "total_s": round(total, 2),
            "rtf": round(total / result.audio_duration, 3),
            "text": text,
        }
        line = (
            f"{path.name[:38]:38s} {row['audio_s']:6.1f}s {row['total_s']:6.1f}s "
            f"{result.audio_duration / total:6.1f}x"
        )
        ref = reference.get(path.name)
        if ref:
            row["similarity"] = round(similarity(ref["text"], text), 4)
            line += f" {ref['total_s'] / total:6.1f}x {row['similarity'] * 100:9.1f}%"
        print(line, flush=True)
        if ref and args.show_diff:
            for change in word_diff(ref["text"], text):
                print(f"      {change}")
        results.append(row)

    audio_total = sum(r["audio_s"] for r in results)
    time_total = sum(r["total_s"] for r in results)
    summary = f"{'TOTAL':38s} {audio_total:6.1f}s {time_total:6.1f}s {audio_total / time_total:6.1f}x"
    if reference:
        ref_total = sum(
            reference[r["file"]]["total_s"] for r in results if r["file"] in reference
        )
        summary += f" {ref_total / time_total:6.1f}x"
    print(summary)

    out = ROOT / "benchmarks" / f"{args.label}.json"
    out.parent.mkdir(exist_ok=True)
    payload = {
        "label": args.label,
        "settings": {k: v for k, v in cfg.model_dump().items() if "TOKEN" not in k},
        "results": results,
    }
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    print(f"→ {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
