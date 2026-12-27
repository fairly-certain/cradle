#!/usr/bin/env bash
set -euo pipefail

usage() {
    cat <<'EOF'
Usage: check-tier.sh <fast|smoke> [--plan] [--base <ref>]

Selects the Cradle packages affected by git changes relative to BASE
(default: origin/main), always including staged, unstaged, deleted, and
untracked files.

Modes:
  fast   Run dev hygiene, then check and test changed packages only
         (skips @tag("fuzz") and @tag("uncached") tests; no lint, no dependants).
  smoke  Run dev hygiene, then check, lint, and run all tests on changed
         packages plus dependants.

Options:
  --plan        Print planned commands without executing them.
  --base <ref>  Diff against <ref> (use HEAD for working tree alone).
  -h, --help    Show this help message and exit.

Environment variables:
  BASE                   Same as --base (default: origin/main).
  PLAN                   Set to 1 to print commands without executing.
  BLOOD                  Path to blood binary (default: ~/.blood/bin/blood,
                         falling back to PATH if unavailable).
  CRADLE_SKIP_GUI_TESTS  Set to 1 to omit cradle_gui from blood test only.
EOF
}

validate_base() {
    case "$1" in
        "")
            printf 'check-tier: --base requires a non-empty ref argument\n' >&2
            usage >&2
            exit 2
            ;;
        -*)
            printf 'check-tier: --base ref cannot start with "-": %s\n' "$1" >&2
            usage >&2
            exit 2
            ;;
    esac
}

mode=""
if [ -z "${BASE+x}" ]; then
    BASE="origin/main"
fi
PLAN="${PLAN:-0}"
CRADLE_SKIP_GUI_TESTS="${CRADLE_SKIP_GUI_TESTS:-0}"

if [ -z "${BLOOD+x}" ] || [ -z "${BLOOD}" ]; then
    default_blood="${HOME}/.blood/bin/blood"
    if [ -x "$default_blood" ]; then
        BLOOD="$default_blood"
    elif command -v blood >/dev/null 2>&1; then
        BLOOD="$(command -v blood)"
    else
        BLOOD="$default_blood"
    fi
fi

while [ "$#" -gt 0 ]; do
    case "$1" in
        -h|--help)
            usage
            exit 0
            ;;
        --plan)
            PLAN=1
            ;;
        --base)
            if [ "$#" -lt 2 ]; then
                printf 'check-tier: --base requires a ref argument\n' >&2
                usage >&2
                exit 2
            fi
            validate_base "$2"
            BASE="$2"
            shift
            ;;
        --base=*)
            base_arg="${1#--base=}"
            validate_base "$base_arg"
            BASE="$base_arg"
            ;;
        -*)
            printf 'check-tier: unknown flag: %s\n' "$1" >&2
            usage >&2
            exit 2
            ;;
        fast|smoke)
            if [ -n "$mode" ]; then
                printf 'check-tier: unexpected extra argument: %s\n' "$1" >&2
                usage >&2
                exit 2
            fi
            mode="$1"
            ;;
        *)
            printf 'check-tier: unknown mode or argument: %s\n' "$1" >&2
            usage >&2
            exit 2
            ;;
    esac
    shift
done

if [ -z "$mode" ]; then
    printf 'check-tier: missing mode (expected fast or smoke)\n' >&2
    usage >&2
    exit 2
fi

validate_base "$BASE"

paths_tmp=""
cleanup() {
    if [ -n "$paths_tmp" ]; then
        rm -f "$paths_tmp"
    fi
}
trap cleanup EXIT INT TERM

repo_root="$(git rev-parse --show-toplevel 2>/dev/null || true)"
if [ -z "$repo_root" ]; then
    script_dir="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
    repo_root="$(CDPATH='' cd -- "${script_dir}/.." && pwd)"
fi
cd "$repo_root"

has_head=0
if git rev-parse --verify --quiet "HEAD^{commit}" >/dev/null 2>&1; then
    has_head=1
fi

effective_base=""
diff_target=""
use_ls_cached=0

if [ "$BASE" = "HEAD" ]; then
    if [ "$has_head" -eq 1 ]; then
        effective_base="HEAD"
        diff_target="HEAD"
    else
        effective_base="HEAD (unborn)"
        use_ls_cached=1
    fi
elif git rev-parse --verify --quiet "${BASE}^{commit}" >/dev/null 2>&1; then
    effective_base="$BASE"
    merge_base=""
    if [ "$has_head" -eq 1 ]; then
        merge_base="$(git merge-base "$BASE" HEAD 2>/dev/null || true)"
    fi
    if [ -n "$merge_base" ]; then
        diff_target="$merge_base"
    else
        diff_target="$BASE"
    fi
else
    printf "check-tier: base ref '%s' not found; falling back to HEAD\n" "$BASE" >&2
    if [ "$has_head" -eq 1 ]; then
        effective_base="HEAD"
        diff_target="HEAD"
    else
        effective_base="HEAD (unborn)"
        use_ls_cached=1
    fi
fi

paths_tmp="$(mktemp "${TMPDIR:-/tmp}/cradle-check-tier.XXXXXX")"
if [ "$use_ls_cached" -eq 1 ]; then
    git ls-files --cached --others --exclude-standard -z >"$paths_tmp"
else
    git diff --name-only --no-renames -z "$diff_target" >"$paths_tmp"
    git ls-files --others --exclude-standard -z >>"$paths_tmp"
fi

full_workspace=0
run_script_tests=0
chg_core=0
chg_providers=0
chg_cradle=0
chg_gui=0

while IFS= read -r -d '' path; do
    [ -z "$path" ] && continue
    case "$path" in
        Makefile|scripts/*)
            run_script_tests=1
            ;;
    esac
    case "$path" in
        workspace.blood|package.lock|blood-lint.json|Makefile)
            full_workspace=1
            ;;
        pkg/core/*.blood|pkg/core/*.c|pkg/core/*.h)
            chg_core=1
            ;;
        pkg/providers/*.blood|pkg/providers/*.c|pkg/providers/*.h)
            chg_providers=1
            ;;
        cmd/cradle/*.blood|cmd/cradle/*.c|cmd/cradle/*.h)
            chg_cradle=1
            ;;
        cmd/cradle-gui/*.blood|cmd/cradle-gui/*.c|cmd/cradle-gui/*.h)
            chg_gui=1
            ;;
        *.blood|*.c|*.h)
            full_workspace=1
            ;;
    esac
done < "$paths_tmp"

format_arg() {
    case "$1" in
        ""|*[!A-Za-z0-9_.,/:=+-]*)
            printf "'%s'" "$(printf '%s' "$1" | sed "s/'/'\\\\''/g")"
            ;;
        *)
            printf '%s' "$1"
            ;;
    esac
}

run_cmd() {
    local rendered=""
    local first=1
    local arg
    for arg in "$@"; do
        if [ "$first" -eq 1 ]; then
            rendered="$(format_arg "$arg")"
            first=0
        else
            rendered="${rendered} $(format_arg "$arg")"
        fi
    done
    if [ "$PLAN" = "1" ]; then
        printf 'plan: %s\n' "$rendered"
        return 0
    fi
    printf '+ %s\n' "$rendered"
    "$@"
}

if [ "$full_workspace" -eq 0 ] \
    && [ "$run_script_tests" -eq 0 ] \
    && [ "$chg_core" -eq 0 ] \
    && [ "$chg_providers" -eq 0 ] \
    && [ "$chg_cradle" -eq 0 ] \
    && [ "$chg_gui" -eq 0 ]; then
    printf 'check-tier [%s]: no Blood files changed (base=%s)\n' "$mode" "$effective_base"
    run_cmd python3 scripts/check-dev-hygiene.py
    exit 0
fi

if [ "$full_workspace" -eq 0 ] \
    && [ "$chg_core" -eq 0 ] \
    && [ "$chg_providers" -eq 0 ] \
    && [ "$chg_cradle" -eq 0 ] \
    && [ "$chg_gui" -eq 0 ] \
    && [ "$run_script_tests" -eq 1 ]; then
    printf 'check-tier [%s]: base=%s scope=scripts\n' "$mode" "$effective_base"
    run_cmd python3 scripts/check-dev-hygiene.py
    run_cmd bash scripts/test-check-tier.sh
    run_cmd python3 scripts/check-dev-hygiene.py --self-test
    exit 0
fi

if [ "$full_workspace" -eq 1 ]; then
    if [ "$run_script_tests" -eq 1 ]; then
        scope_label="workspace scripts"
    else
        scope_label="workspace"
    fi
    printf 'check-tier [%s]: base=%s scope=%s\n' "$mode" "$effective_base" "$scope_label"
    run_cmd python3 scripts/check-dev-hygiene.py
    run_cmd "$BLOOD" check --all-errors
    if [ "$mode" = "smoke" ]; then
        run_cmd "$BLOOD" lint
    fi
    if [ "$mode" = "fast" ]; then
        if [ "$CRADLE_SKIP_GUI_TESTS" = "1" ]; then
            run_cmd "$BLOOD" test --dev --skip-tag fuzz,uncached -k cradle_core. -k cradle_providers. -k cradle.
        else
            run_cmd "$BLOOD" test --dev --skip-tag fuzz,uncached
        fi
    else
        if [ "$CRADLE_SKIP_GUI_TESTS" = "1" ]; then
            run_cmd "$BLOOD" test --dev -k cradle_core. -k cradle_providers. -k cradle.
        else
            run_cmd "$BLOOD" test --dev
        fi
    fi
    if [ "$run_script_tests" -eq 1 ]; then
        run_cmd bash scripts/test-check-tier.sh
        run_cmd python3 scripts/check-dev-hygiene.py --self-test
    fi
    exit 0
fi

sel_core="$chg_core"
sel_providers="$chg_providers"
sel_cradle="$chg_cradle"
sel_gui="$chg_gui"

if [ "$mode" = "smoke" ]; then
    if [ "$chg_core" -eq 1 ]; then
        sel_providers=1
        sel_cradle=1
        sel_gui=1
    fi
    if [ "$chg_providers" -eq 1 ]; then
        sel_cradle=1
        sel_gui=1
    fi
fi

selected_pkgs=()
test_pkgs=()
test_pkg_count=0
scope_label=""

for entry in \
    "pkg/core:${sel_core}" \
    "pkg/providers:${sel_providers}" \
    "cmd/cradle:${sel_cradle}" \
    "cmd/cradle-gui:${sel_gui}"; do
    pkg="${entry%%:*}"
    flag="${entry#*:}"
    if [ "$flag" -eq 1 ]; then
        selected_pkgs+=("$pkg")
        if [ -z "$scope_label" ]; then
            scope_label="$pkg"
        else
            scope_label="${scope_label} ${pkg}"
        fi
        if [ "$CRADLE_SKIP_GUI_TESTS" = "1" ] && [ "$pkg" = "cmd/cradle-gui" ]; then
            continue
        fi
        test_pkgs+=("$pkg")
        test_pkg_count=$((test_pkg_count + 1))
    fi
done

if [ "$run_script_tests" -eq 1 ]; then
    scope_label="${scope_label} scripts"
fi

printf 'check-tier [%s]: base=%s scope=%s\n' "$mode" "$effective_base" "$scope_label"
run_cmd python3 scripts/check-dev-hygiene.py
run_cmd "$BLOOD" check --all-errors ${selected_pkgs[@]+"${selected_pkgs[@]}"}
if [ "$mode" = "smoke" ]; then
    run_cmd "$BLOOD" lint ${selected_pkgs[@]+"${selected_pkgs[@]}"}
fi

if [ "$test_pkg_count" -eq 0 ]; then
    printf 'check-tier [%s]: skipping cradle_gui tests (CRADLE_SKIP_GUI_TESTS=1); no non-GUI test packages selected\n' "$mode"
elif [ "$mode" = "fast" ]; then
    run_cmd "$BLOOD" test --dev --skip-tag fuzz,uncached ${test_pkgs[@]+"${test_pkgs[@]}"}
else
    run_cmd "$BLOOD" test --dev ${test_pkgs[@]+"${test_pkgs[@]}"}
fi

if [ "$run_script_tests" -eq 1 ]; then
    run_cmd bash scripts/test-check-tier.sh
    run_cmd python3 scripts/check-dev-hygiene.py --self-test
fi
