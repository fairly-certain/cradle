#!/usr/bin/env bash
# Surgical workaround for upstream anomalyco/blood#229 on Linux:
# Blood passes -fno-gnu-inline-asm for external .Blood packages, which rejects
# UI_LINUX_DEP_LIB's __asm__(".section .deplibs ...") in pkg/ui/linux/*.c.
# This wrapper drops -fno-gnu-inline-asm ONLY when compiling pkg/ui's linux/*_linux.c.
set -euo pipefail

CC_BIN="${CRADLE_REAL_CC:-}"
if [[ -z "$CC_BIN" ]]; then
  for cand in clang-23 clang-22 clang-21 clang-20 clang-19 clang; do
    if command -v "$cand" >/dev/null 2>&1; then
      CC_BIN="$(command -v "$cand")"
      break
    fi
  done
fi

if [[ -z "$CC_BIN" ]]; then
  echo "blood-cc-linux.sh: no clang binary found on PATH" >&2
  exit 127
fi

is_ui_linux_c=0
for arg in "$@"; do
  case "$arg" in
    */linux/shell_linux.c|*/linux/wgpu_linux.c|*/linux/text_linux.c|*/linux/a11y_linux.c|*/linux/protocols_linux.c)
      is_ui_linux_c=1
      ;;
  esac
done

if [[ "$is_ui_linux_c" -eq 1 ]]; then
  filtered=()
  for arg in "$@"; do
    [[ "$arg" == "-fno-gnu-inline-asm" ]] || filtered+=("$arg")
  done
  exec "$CC_BIN" "${filtered[@]}"
fi

exec "$CC_BIN" "$@"
