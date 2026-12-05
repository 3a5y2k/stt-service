#!/usr/bin/env bash
# Run from the repository root after downloading the chosen checkpoints.
set -eu
export HOST_UID="${HOST_UID:-$(id -u)}" HOST_GID="${HOST_GID:-$(id -g)}"
root="$PWD/umsetzung/benchmarks"
data="$PWD/exchange/out/asr-vergleich/vergleich"
export BENCH_DATA="${BENCH_DATA:-$data}" BENCH_RESULTS="${BENCH_RESULTS:-$data/results}"
test -f "$BENCH_DATA/manifest.json"
mkdir -p "$BENCH_RESULTS"

if (( $# == 0 )); then
  set -- whisper whisper:cpu parakeet cohere granite-ctc granite granite:cpu qwen qwen:cpu voxtral voxtral:cpu
fi
failed=0
for item in "$@"; do
  model=${item%%:*}
  case "$model" in
    whisper|parakeet|cohere|granite-ctc|granite|qwen|voxtral|voxtral-realtime|voxtral-realtime-native) ;;
    *) printf 'Unbekannter Kandidat: %s\n' "$model" >&2; exit 2 ;;
  esac
  service=benchmark
  case "$item" in
    whisper:cpu|granite:cpu|qwen:cpu|voxtral:cpu) service=benchmark-cpu ;;
    voxtral-realtime-native:live) service=benchmark-live ;;
    *:*) printf 'Unbekannte Konfiguration: %s\n' "$item" >&2; exit 2 ;;
  esac
  printf 'Starte %s (%s)\n' "$model" "$service"
  if ! docker compose -f "$root/compose.$model.yml" run --rm --build "$service"; then
    printf 'Lauf fehlgeschlagen: %s\n' "$item" >&2
    failed=1
  fi
done
python3 "$root/report.py" "$BENCH_RESULTS"
exit "$failed"
