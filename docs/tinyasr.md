# TinyASR on the Changed-My-Mind suite

The optional `local-tinyasr` adapter runs the upstream single-threaded WebAssembly
build in a local Node process. No cloud keys, npm packages or extra Python packages
are required. It never downloads assets or sends audio over the network.

## Set up

Use Python 3.11+ and Node 22+ (tested with Node 24). Get these five files from
[TinyASR](https://github.com/dkaraush/tinyasr/tree/c2e03f26442ab2e4b9e14c3919a85eede2f86d84)
and keep them in one directory outside the repository. Leave the model files compressed.
The following example uses a new temporary directory.

```sh
export TINYASR_DIR="$(mktemp -d)"
base="https://raw.githubusercontent.com/dkaraush/tinyasr/c2e03f26442ab2e4b9e14c3919a85eede2f86d84"
curl -fLsS "$base/web/tinyasr.wasm" -o "$TINYASR_DIR/tinyasr.wasm"
for name in silero_vad.onnx.gz tinypar.tpar.gz en-ru-uk.tzf.gz zh.tzf.gz
do
  curl -fLsS "$base/models/$name" -o "$TINYASR_DIR/$name" || exit 1
done
PYTHONPATH=src python3 -m utterbench validate --adapter local-tinyasr
```

## Run locally

The suite's existing audio generator uses macOS `say` and `afconvert`. The adapter
itself accepts 16 kHz mono signed PCM16LE. Keep generated speech local.
Use separate output directories to preserve the checked-in leaderboard.

```sh
run="$(mktemp -d)"
python3 scripts/bench_changed_my_mind.py --engines tinyasr \
  --data-dir "$run/audio" --out-dir "$run/results"
cat "$run/results/summary.md"
```

The opt-in selector runs six cases at nine pauses each. For a quick smoke test,
add `--pauses 0,300`. A restricted set of pauses is a separate experiment.

## Reading the events

- Each clip starts a fresh streaming session. We keep one model warm per language,
  use English or simplified Chinese for the suite, and feed unpaced 20 ms chunks
  at beam 16. Compare the audio cursor for timing. Wall time measures local compute.
- The engine's `eou` head reports a probability at a pause. The adapter emits
  metadata with that confidence, so a tentative pause alone cannot trigger an action.
- Each native `commit` contributes one `final` segment. UtterBench uses that
  sequence to score what a downstream tool acting on finalized text would see.
  A committed segment can occur inside a longer utterance.
- A final paragraph `replace` rewrites the entire recording. The sweep reads
  `formatted_text` after the stream ends. The common runner keeps its original
  concatenation of committed segments. Repeating a replacement as a new segment
  would spuriously double the command.

This integration follows the
[session API](https://github.com/dkaraush/tinyasr/blob/c2e03f26442ab2e4b9e14c3919a85eede2f86d84/src/session.rs).
Upstream code and model files are available under
[Apache-2.0](https://github.com/dkaraush/tinyasr/blob/c2e03f26442ab2e4b9e14c3919a85eede2f86d84/LICENSE).
No third-party binaries, weights, voice recordings or benchmark scores are included.
