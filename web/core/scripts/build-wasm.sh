#!/bin/sh
# The Rust core for the browser (crates/placewise-wasm, #17), into src/wasm/ (generated, not
# committed): cargo's `wasm` profile (opt-level z, fat LTO, panic=abort), the wasm-bindgen glue
# (`--target web`), then wasm-opt. Fails when the module is over UC4's budget (docs/use-cases.md:
# 1.5 MB gzip).
#
# Needs: the wasm32-unknown-unknown target; wasm-bindgen-cli at the version the crate pins
# (0.2.130) and binaryen's wasm-opt, on PATH or as $WASM_BINDGEN and $WASM_OPT. With mise:
#   WASM_BINDGEN="mise x cargo:wasm-bindgen-cli@0.2.130 -- wasm-bindgen" \
#   WASM_OPT="mise x aqua:WebAssembly/binaryen@134.a -- wasm-opt" pnpm build:wasm
set -eu

here=$(cd "$(dirname "$0")/.." && pwd)
root=$(cd "$here/../.." && pwd)
out="$here/src/wasm"
target_dir=${CARGO_TARGET_DIR:-$root/target}
WASM_BINDGEN=${WASM_BINDGEN:-wasm-bindgen}
WASM_OPT=${WASM_OPT:-wasm-opt}
BUDGET_GZIP=1500000

cargo build --manifest-path "$root/Cargo.toml" --profile wasm --target wasm32-unknown-unknown \
  -p placewise-wasm --lib
rm -rf "$out"
mkdir -p "$out"
$WASM_BINDGEN --target web --out-dir "$out" --out-name placewise_wasm \
  "$target_dir/wasm32-unknown-unknown/wasm/placewise_wasm.wasm"
# features: those the module declares (its target_features section, which wasm-bindgen keeps).
# -Oz without inlining: the smallest module (rustc's opt-level z already inlines little; binaryen's
# inlining makes the module smaller raw but larger gzipped)
$WASM_OPT --strip-debug --strip-producers -Oz \
  --flexible-inline-max-function-size=0 --one-caller-inline-max-function-size=0 \
  "$out/placewise_wasm_bg.wasm" -o "$out/placewise_wasm_bg.wasm"

wasm="$out/placewise_wasm_bg.wasm"
raw=$(wc -c < "$wasm" | tr -d ' ')
gz=$(gzip -9 -c "$wasm" | wc -c | tr -d ' ')
printf '{"wasm_bytes": %s, "wasm_gzip_bytes": %s, "budget_gzip_bytes": %s}\n' "$raw" "$gz" "$BUDGET_GZIP" \
  | tee "$out/size.json"
if [ "$gz" -gt "$BUDGET_GZIP" ]; then
  echo "placewise_wasm_bg.wasm is $gz bytes gzipped, over the UC4 budget of $BUDGET_GZIP" >&2
  exit 1
fi
