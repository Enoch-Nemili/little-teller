#!/usr/bin/env bash
# Sets up, scores the untrained model, trains it, scores it again, and compares.
# Safe to stop with Ctrl-C and run again: it carries on from where it was.
#   bash run.sh           everything
#   bash run.sh 2         round 2: lessons on when not to act (needs round 1's results)
#   bash run.sh check     only set up, then time your Mac on 20 conversations (a few minutes)
set -euo pipefail
cd "$(dirname "$0")"
[[ "$(uname -s)-$(uname -m)" == Darwin-arm64 ]] || { echo "This needs a Mac with an Apple chip (M1 or newer)."; exit 1; }

PY=""; for p in python3.12 python3.13 python3.11 python3; do
  if command -v $p >/dev/null && $p -c 'import sys; sys.exit(not (3, 11) <= sys.version_info[:2] <= (3, 13))'; then PY=$p; break; fi; done
[[ -n "$PY" ]] || { echo "Python 3.11 to 3.13 is needed. Install it with: brew install python@3.12"; exit 1; }
if [[ ! -f .venv/ready ]]; then
  echo "== Setting up (once)"; "$PY" -m venv .venv
  .venv/bin/pip install -q --upgrade pip && .venv/bin/pip install -q -e ".[mlx]" && touch .venv/ready
fi
lt() { .venv/bin/little-teller "$@"; }
free=$(df -g . | awk 'NR==2 {print $4}'); (( free >= 3 )) || { echo "Only ${free} GB free. Please make room for about 3 GB."; exit 1; }
echo "Mac: $(sysctl -n machdep.cpu.brand_string), $(( $(sysctl -n hw.memsize) / 1073741824 )) GB memory"

echo "== 1. Practice conversations"; lt build
bigger() { curl -s -m 2 localhost:11434/api/tags | grep -q '"qwen2.5:7b"'; }
if [[ "${1:-}" == check ]]; then
  echo "== Timing 20 conversations (this downloads the 1 GB starting model the first time)"
  rm -rf runs/check; lt train --name check --limit 20
  echo; echo "It works. The 'min left' number above is how long the full training would take."; exit 0
fi
# Nothing on the Mac should go to sleep halfway through.
command -v caffeinate >/dev/null && { caffeinate -i -w $$ & }
if [[ "${1:-}" == 2 ]]; then
  [[ -f results/trained-wording.json && -f runs/teller/adapters.safetensors ]] || { echo "Run round 1 first: bash run.sh"; exit 1; }
  lt build --round 2
  echo "== 2. Round 1's models on the fresh test"; lt score untrained --test fresh; lt score trained --adapter runs/teller --test fresh
  echo "== 3. Training round 2, from scratch";     lt train --name teller-2 --round 2 --epochs 1.6
  echo "== 4. Testing round 2";                    lt score trained-2 --adapter runs/teller-2
  if bigger; then lt score qwen-7b --ollama qwen2.5:7b --test fresh; else echo "(Ollama isn't running, so the 7B skips the fresh test.)"; fi
  echo "== Results"; also=(); [[ -f results/qwen-7b-wording.json ]] && also=(--also qwen-7b)
  lt report untrained trained --second trained-2 ${also[@]+"${also[@]}"}; exit 0
fi
echo "== 2. Before training";  lt score untrained
echo "== 3. Training";         lt train
echo "== 4. After training";   lt score trained --adapter runs/teller
also=()
if bigger; then
  echo "== 5. The bigger 7B model, for comparison"; lt score qwen-7b --ollama qwen2.5:7b --test original --test wording --test new; also=(--also qwen-7b)
else echo "(Ollama isn't running, so the 7B comparison is skipped. Start it and run this again to add it.)"; fi
echo "== Results"; lt report untrained trained ${also[@]+"${also[@]}"}
