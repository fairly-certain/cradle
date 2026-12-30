#!/usr/bin/env bash
set -euo pipefail

unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_CONFIG_PARAMETERS GIT_CONFIG_COUNT
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1

SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
CHECK_TIER="${SCRIPT_DIR}/check-tier.sh"
TEST_SCRIPT="${SCRIPT_DIR}/test-check-tier.sh"
FAKE_BLOOD="/fake/bin/blood"

TMP_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/cradle-check-tier.XXXXXX")"
cleanup() {
    rm -rf "$TMP_ROOT"
}
trap cleanup EXIT INT TERM

passed=0
total=0
failed=0

record_pass() {
    total=$((total + 1))
    passed=$((passed + 1))
    printf 'PASS: %s\n' "$1"
}

record_fail() {
    total=$((total + 1))
    failed=$((failed + 1))
    printf 'FAIL: %s\n' "$1" >&2
    shift
    for line in "$@"; do
        printf '  %s\n' "$line" >&2
    done
}

REPO=""
make_repo() {
    local slug="$1"
    REPO="${TMP_ROOT}/repo-${slug}"
    mkdir -p "$REPO/pkg/core" "$REPO/pkg/providers" "$REPO/cmd/cradle" "$REPO/cmd/cradle-gui" "$REPO/docs" "$REPO/bench" "$REPO/scripts" "$REPO/native" "$REPO/include"
    git -C "$REPO" init -q
    git -C "$REPO" symbolic-ref HEAD refs/heads/main
    git -C "$REPO" config user.name "Test User"
    git -C "$REPO" config user.email "test@example.test"
    git -C "$REPO" config commit.gpgsign false
    git -C "$REPO" config tag.gpgSign false

    printf 'Workspace {}\n' > "$REPO/workspace.blood"
    printf 'lock\n' > "$REPO/package.lock"
    printf 'all:\n' > "$REPO/Makefile"
    printf '#!/usr/bin/env bash\n' > "$REPO/scripts/check-tier.sh"
    printf '#!/usr/bin/env python3\n' > "$REPO/scripts/check-dev-hygiene.py"
    printf '# Cradle\n' > "$REPO/README.md"
    printf '# Notes\n' > "$REPO/docs/notes.md"
    printf 'fn core() {}\n' > "$REPO/pkg/core/core.blood"
    printf 'fn helper() {}\n' > "$REPO/pkg/providers/helper.blood"
    printf 'fn main() {}\n' > "$REPO/cmd/cradle/main.blood"
    printf 'fn gui() {}\n' > "$REPO/cmd/cradle-gui/main.blood"
    printf 'fn bench() {}\n' > "$REPO/bench/bench.blood"
    printf 'int shim(void);\n' > "$REPO/native/shim.c"
    printf 'int ext(void);\n' > "$REPO/include/ext.h"

    git -C "$REPO" add -A
    git -C "$REPO" -c commit.gpgsign=false -c tag.gpgSign=false commit -q -m "initial"
    git -C "$REPO" update-ref refs/remotes/origin/main HEAD
}

OUT_FILE="${TMP_ROOT}/stdout"
ERR_FILE="${TMP_ROOT}/stderr"
LAST_RC=0

run_check_tier() {
    local repo="$1"
    shift
    set +e
    (
        cd "$repo"
        env -u BASE -u PLAN -u CRADLE_SKIP_GUI_TESTS BLOOD="$FAKE_BLOOD" "$CHECK_TIER" "$@"
    ) >"$OUT_FILE" 2>"$ERR_FILE"
    LAST_RC=$?
    set -e
}

run_check_tier_env() {
    local repo="$1"
    local base_val="$2"
    local plan_val="$3"
    local skip_val="$4"
    shift 4
    set +e
    (
        cd "$repo"
        BLOOD="$FAKE_BLOOD" BASE="$base_val" PLAN="$plan_val" CRADLE_SKIP_GUI_TESTS="$skip_val" "$CHECK_TIER" "$@"
    ) >"$OUT_FILE" 2>"$ERR_FILE"
    LAST_RC=$?
    set -e
}

assert_case() {
    local name="$1"
    local expected_rc="$2"
    local expected_out="$3"
    local expected_err="$4"
    local actual_out
    local actual_err
    actual_out="$(cat "$OUT_FILE")"
    actual_err="$(cat "$ERR_FILE")"

    if [ "$LAST_RC" -ne "$expected_rc" ]; then
        record_fail "$name" \
            "expected exit: ${expected_rc}, got: ${LAST_RC}" \
            "stdout: ${actual_out}" \
            "stderr: ${actual_err}"
        return 0
    fi
    if [ "$actual_out" != "$expected_out" ]; then
        record_fail "$name" \
            "stdout mismatch" \
            "expected: [${expected_out}]" \
            "actual:   [${actual_out}]"
        return 0
    fi
    if [ "$actual_err" != "$expected_err" ]; then
        record_fail "$name" \
            "stderr mismatch" \
            "expected: [${expected_err}]" \
            "actual:   [${actual_err}]"
        return 0
    fi
    record_pass "$name"
}

assert_exit_2_usage() {
    local name="$1"
    local expected_err_line="$2"
    local actual_out
    local actual_err
    local first_err_line
    actual_out="$(cat "$OUT_FILE")"
    actual_err="$(cat "$ERR_FILE")"
    if [ "$LAST_RC" -ne 2 ]; then
        record_fail "$name" "expected exit: 2, got: ${LAST_RC}" "stderr: ${actual_err}"
        return 0
    fi
    if [ -n "$actual_out" ]; then
        record_fail "$name" "expected empty stdout, got: [${actual_out}]"
        return 0
    fi
    first_err_line="$(sed -n '1p' "$ERR_FILE")"
    if [ "$first_err_line" != "$expected_err_line" ]; then
        record_fail "$name" \
            "error line mismatch" \
            "expected: [${expected_err_line}]" \
            "actual:   [${first_err_line}]"
        return 0
    fi
    if ! grep -Fx -- 'Usage: check-tier.sh <fast|smoke> [--plan] [--base <ref>]' "$ERR_FILE" >/dev/null; then
        record_fail "$name" "expected exact usage header line on stderr, got: [${actual_err}]"
        return 0
    fi
    record_pass "$name"
}

# 0. Syntax checks
if bash -n "$CHECK_TIER" && bash -n "$TEST_SCRIPT"; then
    record_pass "bash -n syntax check"
else
    record_fail "bash -n syntax check" "syntax check failed"
fi

# 1. pkg/core edit (fast vs smoke)
make_repo core; repo="$REPO"
git -C "$repo" checkout -q -b feat-core
printf 'fn core() { /* edit */ }\n' > "$repo/pkg/core/core.blood"
git -C "$repo" add pkg/core/core.blood
git -C "$repo" -c commit.gpgsign=false -c tag.gpgSign=false commit -q -m "edit core"

run_check_tier_env "$repo" "origin/main" "1" "0" fast
assert_case "pkg/core fast" 0 \
"check-tier [fast]: base=origin/main scope=pkg/core
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors pkg/core
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached pkg/core" ""

run_check_tier_env "$repo" "origin/main" "1" "0" smoke
assert_case "pkg/core smoke" 0 \
"check-tier [smoke]: base=origin/main scope=pkg/core pkg/providers cmd/cradle cmd/cradle-gui
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors pkg/core pkg/providers cmd/cradle cmd/cradle-gui
plan: ${FAKE_BLOOD} lint pkg/core pkg/providers cmd/cradle cmd/cradle-gui
plan: ${FAKE_BLOOD} test --dev pkg/core pkg/providers cmd/cradle cmd/cradle-gui" ""

# 2. pkg/providers edit (fast vs smoke)
make_repo providers; repo="$REPO"
printf 'fn helper() { /* edit */ }\n' > "$repo/pkg/providers/helper.blood"

run_check_tier_env "$repo" "origin/main" "1" "0" fast
assert_case "pkg/providers fast" 0 \
"check-tier [fast]: base=origin/main scope=pkg/providers
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors pkg/providers
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached pkg/providers" ""

run_check_tier_env "$repo" "origin/main" "1" "0" smoke
assert_case "pkg/providers smoke" 0 \
"check-tier [smoke]: base=origin/main scope=pkg/providers cmd/cradle cmd/cradle-gui
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors pkg/providers cmd/cradle cmd/cradle-gui
plan: ${FAKE_BLOOD} lint pkg/providers cmd/cradle cmd/cradle-gui
plan: ${FAKE_BLOOD} test --dev pkg/providers cmd/cradle cmd/cradle-gui" ""

# 3. cmd/cradle edit (fast vs smoke)
make_repo cradle; repo="$REPO"
printf 'fn main() { /* edit */ }\n' > "$repo/cmd/cradle/main.blood"

run_check_tier_env "$repo" "origin/main" "1" "0" fast
assert_case "cmd/cradle fast" 0 \
"check-tier [fast]: base=origin/main scope=cmd/cradle
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors cmd/cradle
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached cmd/cradle" ""

run_check_tier_env "$repo" "origin/main" "1" "0" smoke
assert_case "cmd/cradle smoke" 0 \
"check-tier [smoke]: base=origin/main scope=cmd/cradle
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors cmd/cradle
plan: ${FAKE_BLOOD} lint cmd/cradle
plan: ${FAKE_BLOOD} test --dev cmd/cradle" ""

# 4. cmd/cradle-gui edit (default and CRADLE_SKIP_GUI_TESTS=1)
make_repo gui; repo="$REPO"
printf 'fn gui() { /* edit */ }\n' > "$repo/cmd/cradle-gui/main.blood"

run_check_tier_env "$repo" "origin/main" "1" "0" fast
assert_case "cmd/cradle-gui fast" 0 \
"check-tier [fast]: base=origin/main scope=cmd/cradle-gui
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors cmd/cradle-gui
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached cmd/cradle-gui" ""

run_check_tier_env "$repo" "origin/main" "1" "0" smoke
assert_case "cmd/cradle-gui smoke" 0 \
"check-tier [smoke]: base=origin/main scope=cmd/cradle-gui
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors cmd/cradle-gui
plan: ${FAKE_BLOOD} lint cmd/cradle-gui
plan: ${FAKE_BLOOD} test --dev cmd/cradle-gui" ""

run_check_tier_env "$repo" "origin/main" "1" "1" fast
assert_case "cmd/cradle-gui fast skip gui tests" 0 \
"check-tier [fast]: base=origin/main scope=cmd/cradle-gui
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors cmd/cradle-gui
check-tier [fast]: skipping cradle_gui tests (CRADLE_SKIP_GUI_TESTS=1); no non-GUI test packages selected" ""

run_check_tier_env "$repo" "origin/main" "1" "1" smoke
assert_case "cmd/cradle-gui smoke skip gui tests" 0 \
"check-tier [smoke]: base=origin/main scope=cmd/cradle-gui
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors cmd/cradle-gui
plan: ${FAKE_BLOOD} lint cmd/cradle-gui
check-tier [smoke]: skipping cradle_gui tests (CRADLE_SKIP_GUI_TESTS=1); no non-GUI test packages selected" ""

# 5. Docs-only edit (still runs dev hygiene)
make_repo docs; repo="$REPO"
printf '# Cradle updated\n' > "$repo/README.md"
printf '# Notes updated\n' > "$repo/docs/notes.md"

run_check_tier_env "$repo" "origin/main" "1" "0" fast
assert_case "docs-only fast" 0 \
"check-tier [fast]: no Blood files changed (base=origin/main)
plan: python3 scripts/check-dev-hygiene.py" ""

run_check_tier_env "$repo" "origin/main" "1" "0" smoke
assert_case "docs-only smoke" 0 \
"check-tier [smoke]: no Blood files changed (base=origin/main)
plan: python3 scripts/check-dev-hygiene.py" ""

# 6. Workspace triggers: workspace.blood, package.lock, outside-package *.blood
make_repo ws; repo="$REPO"
printf 'Workspace { toolchain: "0.0.28" }\n' > "$repo/workspace.blood"

run_check_tier_env "$repo" "origin/main" "1" "0" fast
assert_case "workspace.blood fast" 0 \
"check-tier [fast]: base=origin/main scope=workspace
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached" ""

run_check_tier_env "$repo" "origin/main" "1" "0" smoke
assert_case "workspace.blood smoke" 0 \
"check-tier [smoke]: base=origin/main scope=workspace
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors
plan: ${FAKE_BLOOD} lint
plan: ${FAKE_BLOOD} test --dev" ""

run_check_tier_env "$repo" "origin/main" "1" "1" smoke
assert_case "workspace.blood smoke skip gui tests" 0 \
"check-tier [smoke]: base=origin/main scope=workspace
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors
plan: ${FAKE_BLOOD} lint
plan: ${FAKE_BLOOD} test --dev -k cradle_core. -k cradle_providers. -k cradle." ""

make_repo lock; repo="$REPO"
printf 'lock-updated\n' > "$repo/package.lock"

run_check_tier_env "$repo" "origin/main" "1" "1" fast
assert_case "package.lock fast skip gui tests" 0 \
"check-tier [fast]: base=origin/main scope=workspace
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached -k cradle_core. -k cradle_providers. -k cradle." ""

make_repo outside-blood; repo="$REPO"
printf 'fn bench() { /* edit */ }\n' > "$repo/bench/bench.blood"

run_check_tier_env "$repo" "origin/main" "1" "0" fast
assert_case "outside-package blood file fast" 0 \
"check-tier [fast]: base=origin/main scope=workspace
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached" ""

# 7. Untracked .blood file
make_repo untracked; repo="$REPO"
printf 'fn untracked() {}\n' > "$repo/pkg/providers/untracked.blood"

run_check_tier_env "$repo" "origin/main" "1" "0" fast
assert_case "untracked pkg/providers fast" 0 \
"check-tier [fast]: base=origin/main scope=pkg/providers
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors pkg/providers
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached pkg/providers" ""

run_check_tier_env "$repo" "origin/main" "1" "0" smoke
assert_case "untracked pkg/providers smoke" 0 \
"check-tier [smoke]: base=origin/main scope=pkg/providers cmd/cradle cmd/cradle-gui
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors pkg/providers cmd/cradle cmd/cradle-gui
plan: ${FAKE_BLOOD} lint pkg/providers cmd/cradle cmd/cradle-gui
plan: ${FAKE_BLOOD} test --dev pkg/providers cmd/cradle cmd/cradle-gui" ""

# 8. Non-existent base fallback (explicit nonexistent ref and missing origin/main)
make_repo fallback; repo="$REPO"
printf 'fn main() { /* uncommitted */ }\n' > "$repo/cmd/cradle/main.blood"

run_check_tier_env "$repo" "nonexistent-ref" "1" "0" fast
assert_case "nonexistent base fallback" 0 \
"check-tier [fast]: base=HEAD scope=cmd/cradle
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors cmd/cradle
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached cmd/cradle" \
"check-tier: base ref 'nonexistent-ref' not found; falling back to HEAD"

git -C "$repo" update-ref -d refs/remotes/origin/main
run_check_tier "$repo" fast --plan
assert_case "missing origin/main fallback" 0 \
"check-tier [fast]: base=HEAD scope=cmd/cradle
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors cmd/cradle
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached cmd/cradle" \
"check-tier: base ref 'origin/main' not found; falling back to HEAD"

# 9. BASE=HEAD measures working tree alone
make_repo head; repo="$REPO"
git -C "$repo" checkout -q -b feat-head
printf 'fn core() { /* committed */ }\n' > "$repo/pkg/core/core.blood"
git -C "$repo" add pkg/core/core.blood
git -C "$repo" -c commit.gpgsign=false -c tag.gpgSign=false commit -q -m "committed core change"

run_check_tier "$repo" fast --plan --base HEAD
assert_case "BASE=HEAD clean working tree ignores commit" 0 \
"check-tier [fast]: no Blood files changed (base=HEAD)
plan: python3 scripts/check-dev-hygiene.py" ""

printf 'fn main() { /* uncommitted */ }\n' > "$repo/cmd/cradle/main.blood"
run_check_tier_env "$repo" "HEAD" "1" "0" fast
assert_case "BASE=HEAD sees uncommitted only" 0 \
"check-tier [fast]: base=HEAD scope=cmd/cradle
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors cmd/cradle
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached cmd/cradle" ""

# 10. Deleted .blood file scopes its package without passing deleted path
make_repo deleted; repo="$REPO"
rm "$repo/pkg/providers/helper.blood"

run_check_tier_env "$repo" "origin/main" "1" "0" fast
assert_case "deleted .blood file fast" 0 \
"check-tier [fast]: base=origin/main scope=pkg/providers
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors pkg/providers
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached pkg/providers" ""

run_check_tier_env "$repo" "origin/main" "1" "0" smoke
assert_case "deleted .blood file smoke" 0 \
"check-tier [smoke]: base=origin/main scope=pkg/providers cmd/cradle cmd/cradle-gui
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors pkg/providers cmd/cradle cmd/cradle-gui
plan: ${FAKE_BLOOD} lint pkg/providers cmd/cradle cmd/cradle-gui
plan: ${FAKE_BLOOD} test --dev pkg/providers cmd/cradle cmd/cradle-gui" ""

# 10b. Cross-package rename marks both source and destination (--no-renames)
make_repo renamed; repo="$REPO"
git -C "$repo" mv pkg/core/core.blood pkg/providers/moved.blood

run_check_tier_env "$repo" "origin/main" "1" "0" fast
assert_case "rename across packages fast" 0 \
"check-tier [fast]: base=origin/main scope=pkg/core pkg/providers
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors pkg/core pkg/providers
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached pkg/core pkg/providers" ""

# 11. Unknown mode/flag and invalid/option-shaped base exit with code 2
make_repo bad-args; repo="$REPO"
run_check_tier "$repo" bogus
assert_exit_2_usage "unknown mode exits 2" "check-tier: unknown mode or argument: bogus"

run_check_tier "$repo" --unknown-flag fast
assert_exit_2_usage "unknown flag exits 2" "check-tier: unknown flag: --unknown-flag"

run_check_tier "$repo"
assert_exit_2_usage "missing mode exits 2" "check-tier: missing mode (expected fast or smoke)"

run_check_tier "$repo" fast --base
assert_exit_2_usage "missing --base arg exits 2" "check-tier: --base requires a ref argument"

run_check_tier "$repo" fast --base --plan
assert_exit_2_usage "option-shaped --base arg exits 2" 'check-tier: --base ref cannot start with "-": --plan'

run_check_tier "$repo" fast --base=--plan
assert_exit_2_usage "option-shaped --base= arg exits 2" 'check-tier: --base ref cannot start with "-": --plan'

run_check_tier_env "$repo" "--plan" "1" "0" fast
assert_exit_2_usage "option-shaped BASE env exits 2" 'check-tier: --base ref cannot start with "-": --plan'

run_check_tier_env "$repo" "" "1" "0" fast
assert_exit_2_usage "empty BASE env exits 2" "check-tier: --base requires a non-empty ref argument"

# 12. NUL-delimited special paths: non-ASCII (staged & untracked), spaces, double quotes
make_repo special-utf8-staged; repo="$REPO"
printf 'fn accent() {}\n' > "$repo/pkg/core/é.blood"
git -C "$repo" add -- "pkg/core/é.blood"

run_check_tier_env "$repo" "origin/main" "1" "0" fast
assert_case "non-ASCII staged path fast" 0 \
"check-tier [fast]: base=origin/main scope=pkg/core
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors pkg/core
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached pkg/core" ""

make_repo special-utf8-untracked; repo="$REPO"
printf 'fn accent() {}\n' > "$repo/pkg/core/é.blood"

run_check_tier_env "$repo" "origin/main" "1" "0" fast
assert_case "non-ASCII untracked path fast" 0 \
"check-tier [fast]: base=origin/main scope=pkg/core
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors pkg/core
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached pkg/core" ""

make_repo special-space; repo="$REPO"
printf 'fn spaced() {}\n' > "$repo/pkg/providers/with space.blood"

run_check_tier_env "$repo" "origin/main" "1" "0" fast
assert_case "filename with spaces fast" 0 \
"check-tier [fast]: base=origin/main scope=pkg/providers
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors pkg/providers
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached pkg/providers" ""

make_repo special-quote; repo="$REPO"
printf 'fn quoted() {}\n' > "$repo/cmd/cradle/quoted\"name.blood"

run_check_tier_env "$repo" "origin/main" "1" "0" fast
assert_case "filename with double quotes fast" 0 \
"check-tier [fast]: base=origin/main scope=cmd/cradle
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors cmd/cradle
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached cmd/cradle" ""

# 13. Build-input & script-test triggers (scripts/*, Makefile, *.c/*.h)
make_repo scripts-only; repo="$REPO"
printf '# comment\n' >> "$repo/scripts/check-tier.sh"

run_check_tier_env "$repo" "origin/main" "1" "0" fast
assert_case "scripts-only fast" 0 \
"check-tier [fast]: base=origin/main scope=scripts
plan: python3 scripts/check-dev-hygiene.py
plan: bash scripts/test-check-tier.sh
plan: python3 scripts/check-dev-hygiene.py --self-test" ""

run_check_tier_env "$repo" "origin/main" "1" "0" smoke
assert_case "scripts-only smoke" 0 \
"check-tier [smoke]: base=origin/main scope=scripts
plan: python3 scripts/check-dev-hygiene.py
plan: bash scripts/test-check-tier.sh
plan: python3 scripts/check-dev-hygiene.py --self-test" ""

make_repo hygiene-script-only; repo="$REPO"
printf '# update\n' >> "$repo/scripts/check-dev-hygiene.py"

run_check_tier_env "$repo" "origin/main" "1" "0" fast
assert_case "hygiene script edit fast" 0 \
"check-tier [fast]: base=origin/main scope=scripts
plan: python3 scripts/check-dev-hygiene.py
plan: bash scripts/test-check-tier.sh
plan: python3 scripts/check-dev-hygiene.py --self-test" ""

make_repo makefile; repo="$REPO"
printf '# updated\n' >> "$repo/Makefile"

run_check_tier_env "$repo" "origin/main" "1" "0" fast
assert_case "Makefile fast" 0 \
"check-tier [fast]: base=origin/main scope=workspace scripts
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached
plan: bash scripts/test-check-tier.sh
plan: python3 scripts/check-dev-hygiene.py --self-test" ""

run_check_tier_env "$repo" "origin/main" "1" "0" smoke
assert_case "Makefile smoke" 0 \
"check-tier [smoke]: base=origin/main scope=workspace scripts
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors
plan: ${FAKE_BLOOD} lint
plan: ${FAKE_BLOOD} test --dev
plan: bash scripts/test-check-tier.sh
plan: python3 scripts/check-dev-hygiene.py --self-test" ""

run_check_tier_env "$repo" "origin/main" "1" "1" smoke
assert_case "Makefile smoke skip gui tests" 0 \
"check-tier [smoke]: base=origin/main scope=workspace scripts
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors
plan: ${FAKE_BLOOD} lint
plan: ${FAKE_BLOOD} test --dev -k cradle_core. -k cradle_providers. -k cradle.
plan: bash scripts/test-check-tier.sh
plan: python3 scripts/check-dev-hygiene.py --self-test" ""

make_repo pkg-c; repo="$REPO"
printf 'int native_fn(void) { return 0; }\n' > "$repo/pkg/providers/native.c"

run_check_tier_env "$repo" "origin/main" "1" "0" fast
assert_case "package .c file fast" 0 \
"check-tier [fast]: base=origin/main scope=pkg/providers
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors pkg/providers
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached pkg/providers" ""

run_check_tier_env "$repo" "origin/main" "1" "0" smoke
assert_case "package .c file smoke" 0 \
"check-tier [smoke]: base=origin/main scope=pkg/providers cmd/cradle cmd/cradle-gui
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors pkg/providers cmd/cradle cmd/cradle-gui
plan: ${FAKE_BLOOD} lint pkg/providers cmd/cradle cmd/cradle-gui
plan: ${FAKE_BLOOD} test --dev pkg/providers cmd/cradle cmd/cradle-gui" ""

make_repo pkg-h; repo="$REPO"
printf '#define DEFS_OK 1\n' > "$repo/pkg/core/defs.h"

run_check_tier_env "$repo" "origin/main" "1" "0" fast
assert_case "package .h file fast" 0 \
"check-tier [fast]: base=origin/main scope=pkg/core
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors pkg/core
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached pkg/core" ""

make_repo outside-c; repo="$REPO"
printf 'int shim(void) { return 1; }\n' > "$repo/native/shim.c"

run_check_tier_env "$repo" "origin/main" "1" "0" fast
assert_case "outside-package .c file fast" 0 \
"check-tier [fast]: base=origin/main scope=workspace
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached" ""

make_repo outside-h; repo="$REPO"
printf 'int ext(void) { return 1; }\n' > "$repo/include/ext.h"

run_check_tier_env "$repo" "origin/main" "1" "0" fast
assert_case "outside-package .h file fast" 0 \
"check-tier [fast]: base=origin/main scope=workspace
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached" ""

make_repo scripts-and-cradle; repo="$REPO"
printf '# comment\n' >> "$repo/scripts/check-tier.sh"
printf 'fn main() { /* edit */ }\n' > "$repo/cmd/cradle/main.blood"

run_check_tier_env "$repo" "origin/main" "1" "0" fast
assert_case "scripts + cmd/cradle fast" 0 \
"check-tier [fast]: base=origin/main scope=cmd/cradle scripts
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors cmd/cradle
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached cmd/cradle
plan: bash scripts/test-check-tier.sh
plan: python3 scripts/check-dev-hygiene.py --self-test" ""

run_check_tier_env "$repo" "origin/main" "1" "0" smoke
assert_case "scripts + cmd/cradle smoke" 0 \
"check-tier [smoke]: base=origin/main scope=cmd/cradle scripts
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors cmd/cradle
plan: ${FAKE_BLOOD} lint cmd/cradle
plan: ${FAKE_BLOOD} test --dev cmd/cradle
plan: bash scripts/test-check-tier.sh
plan: python3 scripts/check-dev-hygiene.py --self-test" ""

make_repo scripts-shim-c; repo="$REPO"
printf 'int shim(void) { return 0; }\n' > "$repo/scripts/shim.c"

run_check_tier_env "$repo" "origin/main" "1" "0" fast
assert_case "scripts/*.c cumulative fast" 0 \
"check-tier [fast]: base=origin/main scope=workspace scripts
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached
plan: bash scripts/test-check-tier.sh
plan: python3 scripts/check-dev-hygiene.py --self-test" ""

run_check_tier_env "$repo" "origin/main" "1" "0" smoke
assert_case "scripts/*.c cumulative smoke" 0 \
"check-tier [smoke]: base=origin/main scope=workspace scripts
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors
plan: ${FAKE_BLOOD} lint
plan: ${FAKE_BLOOD} test --dev
plan: bash scripts/test-check-tier.sh
plan: python3 scripts/check-dev-hygiene.py --self-test" ""

make_repo scripts-defs-h; repo="$REPO"
printf '#define SCRIPT_DEFS 1\n' > "$repo/scripts/defs.h"

run_check_tier_env "$repo" "origin/main" "1" "0" fast
assert_case "scripts/*.h cumulative fast" 0 \
"check-tier [fast]: base=origin/main scope=workspace scripts
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors
plan: ${FAKE_BLOOD} test --dev --skip-tag fuzz,uncached
plan: bash scripts/test-check-tier.sh
plan: python3 scripts/check-dev-hygiene.py --self-test" ""

make_repo scripts-aux-blood; repo="$REPO"
printf 'fn aux() {}\n' > "$repo/scripts/aux.blood"

run_check_tier_env "$repo" "origin/main" "1" "0" smoke
assert_case "scripts/*.blood cumulative smoke" 0 \
"check-tier [smoke]: base=origin/main scope=workspace scripts
plan: python3 scripts/check-dev-hygiene.py
plan: ${FAKE_BLOOD} check --all-errors
plan: ${FAKE_BLOOD} lint
plan: ${FAKE_BLOOD} test --dev
plan: bash scripts/test-check-tier.sh
plan: python3 scripts/check-dev-hygiene.py --self-test" ""

printf 'PASS: %d/%d tests\n' "$passed" "$total"
if [ "$failed" -ne 0 ]; then
    exit 1
fi
