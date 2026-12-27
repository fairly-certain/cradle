#!/usr/bin/env python3
"""Static dev-hygiene gate for the Cradle Blood workspace.

Zero external dependencies (Python 3.9+ stdlib only).
"""

from __future__ import annotations

import os
import re
import sys
import time
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Sequence, Set, Tuple

RULE_NO_FULL_LTO = "no-full-lto-in-dev"
RULE_NO_EPHEMERAL_DB = "no-ephemeral-blood-db"
RULE_NO_FILE_TEST = "no-file-level-blood-test"
RULE_NO_VM_ENGINE = "no-vm-engine-on-sim-pkgs"
RULE_TAG_UNCACHEABLE = "tag-uncacheable-tests"
RULE_NO_LINT_ALLOWLIST = "no-lint-allowlist-regressions"
RULE_AGENTS_DOCS_SYNC = "agents-docs-sync"
RULE_FILE_SIZE_RATCHET = "file-size-ratchet"
FILE_SIZE_CAP = 750
FILE_SIZE_OWED_REL = "scripts/file-size-owed.json"

NO_FULL_LTO_TARGETS = frozenset(
    {
        "dev",
        "fast",
        "smoke",
        "check",
        "test",
        "test-dev",
        "build-dev",
        "build-gui-dev",
        "build-all-dev",
        "build",
        "build-gui",
        "build-all",
    }
)
NO_OPT_3_TARGETS = frozenset(
    {
        "dev",
        "fast",
        "smoke",
        "check",
        "build-dev",
        "build-gui-dev",
        "build-all-dev",
    }
)

BLOOD_GLOBAL_VALUE_FLAGS = frozenset(
    {
        "--db",
        "--slot",
        "--store-branch",
        "--color",
        "--format",
        "--self-profile-trace",
    }
)
BLOOD_GLOBAL_BOOL_FLAGS = frozenset(
    {
        "--self-profile",
        "--self-profile-json",
        "--all-errors",
        "--frozen",
        "--read-only-store",
        "--json",
        "--no-color",
    }
)
BLOOD_TEST_VALUE_FLAGS = frozenset(
    {
        "-k",
        "--tag",
        "--skip-tag",
        "--seed",
        "--seeds",
        "--fuzz",
        "--replay",
        "--trials",
        "--shrink-probes",
        "--engine",
        "--trace",
        "--timeout",
        "--slowest",
    }
)

SHELL_KEYWORDS = frozenset({"if", "then", "elif", "else", "while", "until", "do", "!", "{"})
SHELL_SEPARATORS = frozenset({"&&", "||", ";", "|", "|&", "&", "(", ")", "\n"})
SHELL_REDIRS = frozenset({">", ">>", "<", "<<", "<<<", ">&", "<&", "&>", "&>>", ">|"})

REQUIRED_AGENTS_DOCS = (
    "make fast",
    "make smoke",
    "make check",
    "make pre-push",
    "make hygiene",
    "scripts/check-dev-hygiene.py",
)
REQUIRED_AGENTS_DOC_RES = tuple(
    (
        needle,
        re.compile(r"(?<![A-Za-z0-9_/-])" + re.escape(needle) + r"(?![A-Za-z0-9_/-])"),
    )
    for needle in REQUIRED_AGENTS_DOCS
)

ASSIGN_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", re.DOTALL)
MAKE_DEFINE_RE = re.compile(
    r"^\s*(?:(?:export|override|private)\s+)*define\s+([A-Za-z_][A-Za-z0-9_.-]*)(?:\s*(?:=|:=|::=|\?=|\+=).*)?$"
)
MAKE_ENDEF_RE = re.compile(r"^\s*endef(?:\s|$)")
MAKE_DIRECTIVE_RE = re.compile(
    r"^\s*(?:ifeq|ifneq|ifdef|ifndef|else|endif|-?include|sinclude|vpath)\b"
)
MAKE_ASSIGN_RE = re.compile(
    r"^\s*(?:(?:export|override|private)\s+)*"
    r"([A-Za-z_][A-Za-z0-9_.-]*)\s*(\?=|:=|::=|\+=|=(?!=))(.*)$"
)
MAKE_TARGET_VAR_RE = re.compile(
    r"^\s*([^:=\s][^:=]*?)\s*:\s*"
    r"(?:(?:export|override|private)\s+)*"
    r"([A-Za-z_][A-Za-z0-9_.-]*)\s*(\?=|:=|::=|\+=|=(?!=))(.*)$"
)
MAKE_VAR_REF_RE = re.compile(
    r"\$\$|\$\(([A-Za-z0-9_][A-Za-z0-9_.-]*)\)|\$\{([A-Za-z0-9_][A-Za-z0-9_.-]*)\}"
)
MAKE_CALL_RE = re.compile(r"\$(?:\(call\s+([A-Za-z_][A-Za-z0-9_.-]*)(?:,([^)]*))?\)|\{call\s+([A-Za-z_][A-Za-z0-9_.-]*)(?:,([^}]*))?\})")
MAKE_EXPORT_RE = re.compile(r"^\s*export\s+(.*)$")

MKTEMP_SUB_RE = re.compile(r"(?:\$\(\s*(?:shell\s+)?mktemp\b|`\s*mktemp\b)")
TMP_BLOOD_DB_RE = re.compile(
    r"^(?:/tmp|/private/tmp|\$TMPDIR|\$\{TMPDIR(?:[^}]*)\})/blood-db"
)
CHECKOUT_DB_VAR_RE = re.compile(
    r"^(?:\$(?:PWD|repo_root|REPO_ROOT)"
    r"|\$\{(?:PWD|repo_root|REPO_ROOT)(?:[^}]*)\}"
    r"|\$\((?:CURDIR|PWD|\s*pwd\s*|\s*git\s+rev-parse\s+--show-toplevel\s*)\)"
    r"|`\s*pwd\s*`)"
    r"(?:/|$)"
)
VAR_EXTRACT_RE = re.compile(
    r"\$(?:([A-Za-z_][A-Za-z0-9_]*)"
    r"|\{([A-Za-z_][A-Za-z0-9_]*)(?:[^}]*)\}"
    r"|\(([A-Za-z_][A-Za-z0-9_]*)\))"
)

BLOOD_EXEC_VAR_RE = re.compile(
    r"^\$(?:BLOOD|\{BLOOD(?::-[^}]*)?\}|\(BLOOD\))$"
)

SHELL_FN_HEADER_RE = re.compile(
    r"^\s*(?:function\s+([A-Za-z_][A-Za-z0-9_-]*)\s*(?:\(\s*\))?|([A-Za-z_][A-Za-z0-9_-]*)\s*\(\s*\))\s*(\{)?(.*)$"
)

YAML_KEY_RE = re.compile(r"^([ ]*)(-\s+)?([A-Za-z0-9_.-]+)\s*:\s*(.*)$")
YAML_BLOCK_SCALAR_RE = re.compile(
    r"^([|>])(?:([+-])([1-9]?)|([1-9]?)([+-]?))(?:\s+#.*)?$"
)
YAML_ENV_ENTRY_RE = re.compile(
    r"""^\s*(?:["']?([A-Za-z_][A-Za-z0-9_]*)["']?)\s*:\s*(.*)$"""
)
YAML_FLOW_VM_RE = re.compile(
    r"""\bBLOOD_TEST_VM\s*:\s*["']?1["']?(?=[,\s}]|$)"""
)

RAW_STR_PROBE_RE = re.compile(r'r#*"')
BLOOD_SIMPLE_MASK_RE = re.compile(
    r'//[^\n]*'
    r'|"[^"\\]*(?:\\.[^"\\]*)*"'
    r"|'(?:\\'|\\[^'\n]{1,14}|[^'\\\n])'"
)
BLOOD_FAST_MASK_RE = re.compile(
    r'//[^\n]*'
    r'|"""[^"\\]*(?:(?:\\.|"(?!""))[^"\\]*)*"""'
    r'|(?<![A-Za-z0-9_])r(#*)"[\s\S]*?"\1'
    r'|"[^"\\]*(?:\\.[^"\\]*)*"'
    r"|'(?:\\'|\\[^'\n]{1,14}|[^'\\\n])'"
)
BLOOD_LEX_CODE_RE = re.compile(r'//|/\*|"""|"[^"\\$\n]*(?:\\.[^"\\$\n]*)*"|"|\'|r(?:#*")')
BLOOD_LEX_INTERP_CODE_RE = re.compile(r'[{}]|//|/\*|"""|"[^"\\$\n]*(?:\\.[^"\\$\n]*)*"|"|\'|r(?:#*")')
BLOOD_LEX_STR_RE = re.compile(r'\\.|"|\$\{')
BLOOD_LEX_TRIPLE_STR_RE = re.compile(r'\\.|"""|\$\{')
NON_NL_RE = re.compile(r"[^\n]+")
EXTERN_SERVICE_DECL_RE = re.compile(
    r"extern\s+service\s+([A-Za-z_][A-Za-z0-9_]*)\b"
)
STD_UNCACHEABLE_SVC_RE = re.compile(
    r"std(?:\.[A-Za-z_][A-Za-z0-9_]*)*\.(?:Libc|Host|FsSys|ExitCleanup)\b"
)
TEST_DECL_RE = re.compile(r'test\s+"')
FN_DECL_RE = re.compile(r"fn\s+([A-Za-z_][A-Za-z0-9_.]*)\s*(?:<[^>{]*>)?\s*\(")
FN_LINE_PREFIX_RE = re.compile(r"^[ \t]*(?:(?:pub|priv)\s+)*$")
TAG_ATTR_RE = re.compile(r"@tag\s*\(([^)]*)\)")
QUOTED_STR_RE = re.compile(r'"((?:\\.|[^"\\])*)"')
SEED_PARAM_RE = re.compile(r"seed\s*:\s*u64\b")
EXTERN_SERVICE_USE_RE = re.compile(r"extern\s+service\b")
PERF_NOW_NS_RE = re.compile(r"std\.perf\.now_ns\b")
FORK_BLOCK_RE = re.compile(r"fork\s*\{")


class Finding(NamedTuple):
    relpath: str
    line: int
    rule: str
    message: str

    def format(self) -> str:
        return f"{self.relpath}:{self.line}: [{self.rule}] {self.message}"


class LogicalLine(NamedTuple):
    line: int
    text: str


class MakeRecipeLine(NamedTuple):
    target: str
    line: int
    raw: str
    expanded: str


class ParsedMakefile(NamedTuple):
    vars: Dict[str, str]
    top_assignments: List[Tuple[int, str, str]]
    target_vars: Dict[str, Dict[str, str]]
    defines: Dict[str, Tuple[int, List[str]]]
    recipes: List[MakeRecipeLine]


class ShellCommand(NamedTuple):
    assignments: List[Tuple[str, str]]
    argv: List[str]


class ShellWrappers(NamedTuple):
    forwarders: Set[str]
    blood_wrappers: Dict[str, Tuple[str, List[str]]]


def _has_odd_trailing_backslashes(s: str) -> bool:
    count = 0
    idx = len(s) - 1
    while idx >= 0 and s[idx] == "\\":
        count += 1
        idx -= 1
    return (count % 2) == 1


def _strip_inline_comment(text: str) -> str:
    """Strip an unquoted '#' comment from Make/YAML scalar text."""
    in_single = False
    in_double = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and in_double and i + 1 < n:
            i += 2
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if i == 0 or text[i - 1].isspace():
                return text[:i].rstrip()
        i += 1
    return text.rstrip()


def _strip_matching_quotes(val: str) -> str:
    val = val.strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        inner = val[1:-1]
        if val[0] == "'":
            return inner.replace("''", "'")
        return inner.replace('\\"', '"').replace("\\\\", "\\")
    return val


def _expand_make_vars(
    text: str,
    vars_map: Dict[str, str],
    preserve_blood: bool = True,
) -> str:
    cur = text
    for _ in range(5):
        changed = False

        def repl(match: re.Match[str]) -> str:
            nonlocal changed
            token = match.group(0)
            if token == "$$":
                return "$$"
            name = match.group(1) or match.group(2)
            if preserve_blood and name == "BLOOD":
                return token
            if name in vars_map:
                changed = True
                return vars_map[name]
            return token

        nxt = MAKE_VAR_REF_RE.sub(repl, cur)
        cur = nxt
        if not changed:
            break
    return cur


def _strip_make_prefix(cmd: str) -> str:
    i = 0
    n = len(cmd)
    while i < n and cmd[i] in "@-+ \t":
        i += 1
    return cmd[i:]


def _expand_make_macro_lines(
    cmd: str,
    merged_vars: Dict[str, str],
    defines: Dict[str, Tuple[int, List[str]]],
    seen: Set[str],
) -> List[str]:
    """Expand $(NAME) / $(call NAME,args...) references to Make define blocks into command lines."""
    if not defines or "$" not in cmd:
        return [cmd]

    # Check $(call NAME,arg1,arg2) first.
    cm = MAKE_CALL_RE.search(cmd)
    if cm:
        macro_name = cm.group(1) or cm.group(3)
        raw_args = cm.group(2) if cm.group(1) is not None else cm.group(4)
        if macro_name in defines and macro_name not in seen:
            _, body_lines = defines[macro_name]
            call_vars = dict(merged_vars)
            if raw_args is not None:
                for idx, arg in enumerate(raw_args.split(","), start=1):
                    call_vars[str(idx)] = arg.strip()
            out_lines: List[str] = []
            nxt_seen = seen | {macro_name}
            prefix = cmd[: cm.start()]
            suffix = cmd[cm.end() :]
            for b_idx, bline in enumerate(body_lines):
                piece = bline
                if b_idx == 0:
                    piece = prefix + piece
                if b_idx == len(body_lines) - 1:
                    piece = piece + suffix
                piece = _strip_make_prefix(piece)
                piece = _expand_make_vars(piece, call_vars, preserve_blood=True)
                out_lines.extend(_expand_make_macro_lines(piece, call_vars, defines, nxt_seen))
            return out_lines

    # Check direct $(NAME) / ${NAME} macro invocation.
    for vm in MAKE_VAR_REF_RE.finditer(cmd):
        if vm.group(0) == "$$":
            continue
        macro_name = vm.group(1) or vm.group(2)
        if macro_name in defines and macro_name not in seen:
            _, body_lines = defines[macro_name]
            out_lines = []
            nxt_seen = seen | {macro_name}
            prefix = cmd[: vm.start()]
            suffix = cmd[vm.end() :]
            for b_idx, bline in enumerate(body_lines):
                piece = bline
                if b_idx == 0:
                    piece = prefix + piece
                if b_idx == len(body_lines) - 1:
                    piece = piece + suffix
                piece = _strip_make_prefix(piece)
                piece = _expand_make_vars(piece, merged_vars, preserve_blood=True)
                out_lines.extend(_expand_make_macro_lines(piece, merged_vars, defines, nxt_seen))
            return out_lines

    return [cmd]


def parse_makefile(content: str) -> ParsedMakefile:
    raw_lines = content.splitlines()
    vars_map: Dict[str, str] = {}
    top_assignments: List[Tuple[int, str, str]] = []
    target_vars: Dict[str, Dict[str, str]] = {}
    defines: Dict[str, Tuple[int, List[str]]] = {}
    recipes: List[MakeRecipeLine] = []
    raw_recipes: List[Tuple[str, int, str]] = []

    current_targets: List[str] = []
    define_depth = 0
    active_define_name: Optional[str] = None
    active_define_start = 0
    active_define_body: List[str] = []
    i = 0
    n = len(raw_lines)

    while i < n:
        raw = raw_lines[i]
        line_no = i + 1

        if define_depth > 0:
            if not raw.startswith("\t") and MAKE_DEFINE_RE.match(raw):
                define_depth += 1
                active_define_body.append(raw)
                i += 1
                continue
            if not raw.startswith("\t") and MAKE_ENDEF_RE.match(raw):
                define_depth -= 1
                if define_depth == 0:
                    if active_define_name is not None:
                        defines[active_define_name] = (
                            active_define_start,
                            _join_define_lines(active_define_body),
                        )
                    active_define_name = None
                    active_define_body = []
                else:
                    active_define_body.append(raw)
                i += 1
                continue
            active_define_body.append(raw)
            i += 1
            continue

        if not raw.startswith("\t"):
            dm = MAKE_DEFINE_RE.match(raw)
            if dm:
                define_depth = 1
                active_define_name = dm.group(1)
                active_define_start = line_no
                active_define_body = []
                current_targets = []
                i += 1
                continue

        # Join backslash-newline continuations preserving start line_no.
        parts = [raw]
        j = i
        while _has_odd_trailing_backslashes(raw_lines[j]) and j + 1 < n:
            parts[-1] = parts[-1][:-1]
            j += 1
            nxt = raw_lines[j]
            if raw.startswith("\t"):
                parts.append(nxt.lstrip("\t "))
            else:
                parts.append(nxt.lstrip(" \t"))
        joined = " ".join(parts)
        i = j + 1

        stripped = joined.strip()
        if not stripped:
            continue

        if joined.startswith("\t"):
            if current_targets:
                cmd = _strip_make_prefix(joined[1:])
                for tgt in current_targets:
                    raw_recipes.append((tgt, line_no, cmd))
            continue

        if stripped.startswith("#"):
            continue

        if MAKE_DIRECTIVE_RE.match(joined):
            continue

        # Check Make assignment: VAR := val, VAR ?= val, VAR = val, etc.
        assign_m = MAKE_ASSIGN_RE.match(joined)
        if assign_m:
            var_name, op, raw_val = assign_m.group(1), assign_m.group(2), assign_m.group(3)
            val = _strip_inline_comment(raw_val).strip()
            current_targets = []
            if op == "?=":
                if var_name not in vars_map:
                    vars_map[var_name] = val
            elif op == "+=":
                prev = vars_map.get(var_name, "")
                vars_map[var_name] = (prev + " " + val).strip() if prev else val
            else:
                vars_map[var_name] = val
            top_assignments.append((line_no, var_name, val))
            continue

        # Check bare `export VAR` without assignment.
        exp_m = MAKE_EXPORT_RE.match(joined)
        if exp_m and ":" not in exp_m.group(1):
            current_targets = []
            continue

        # Check target-specific variable assignment: `target: VAR = val`.
        tvar_m = MAKE_TARGET_VAR_RE.match(joined)
        if tvar_m:
            tgt_part, var_name, op, raw_val = (
                tvar_m.group(1),
                tvar_m.group(2),
                tvar_m.group(3),
                tvar_m.group(4),
            )
            val = _strip_inline_comment(raw_val).strip()
            targets = [t for t in tgt_part.split() if t and not t.startswith(".")]
            current_targets = []
            for tgt in targets:
                tv = target_vars.setdefault(tgt, {})
                if op == "?=":
                    tv.setdefault(var_name, val)
                elif op == "+=":
                    prev = tv.get(var_name, vars_map.get(var_name, ""))
                    tv[var_name] = (prev + " " + val).strip() if prev else val
                else:
                    tv[var_name] = val
                raw_recipes.append((tgt, line_no, f"{var_name}={val}"))
            continue

        # Check target rule line: `targets: [prereqs] [; inline-recipe]`.
        colon_idx = _find_unquoted_colon(joined)
        if colon_idx >= 0:
            lhs = joined[:colon_idx].strip()
            rhs = joined[colon_idx + 1 :]
            if rhs.startswith(":"):
                rhs = rhs[1:]
            targets = [t for t in lhs.split() if t]
            current_targets = targets
            semi_idx = _find_unquoted_char(rhs, ";")
            if semi_idx >= 0:
                inline_cmd = _strip_make_prefix(rhs[semi_idx + 1 :])
                for tgt in current_targets:
                    raw_recipes.append((tgt, line_no, inline_cmd))
            continue

        current_targets = []

    for tgt, line_no, raw_cmd in raw_recipes:
        merged_vars = dict(vars_map)
        if tgt in target_vars:
            merged_vars.update(target_vars[tgt])
        macro_expanded = _expand_make_macro_lines(raw_cmd, merged_vars, defines, set())
        for piece in macro_expanded:
            expanded = _expand_make_vars(piece, merged_vars, preserve_blood=True).replace("$$", "$")
            if expanded.strip():
                recipes.append(
                    MakeRecipeLine(target=tgt, line=line_no, raw=raw_cmd, expanded=expanded)
                )

    return ParsedMakefile(
        vars=vars_map,
        top_assignments=top_assignments,
        target_vars=target_vars,
        defines=defines,
        recipes=recipes,
    )


def _join_define_lines(body_lines: Sequence[str]) -> List[str]:
    out: List[str] = []
    i = 0
    n = len(body_lines)
    while i < n:
        line = body_lines[i]
        parts = [line]
        j = i
        while _has_odd_trailing_backslashes(body_lines[j]) and j + 1 < n:
            parts[-1] = parts[-1][:-1]
            j += 1
            parts.append(body_lines[j].lstrip(" \t"))
        joined = " ".join(parts).strip()
        if joined and not joined.startswith("#"):
            out.append(joined)
        i = j + 1
    return out


def _find_unquoted_colon(line: str) -> int:
    in_single = False
    in_double = False
    paren_depth = 0
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if ch == "\\" and in_double and i + 1 < n:
            i += 2
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif not in_single and not in_double:
            if ch == "#" and (i == 0 or line[i - 1].isspace()):
                return -1
            if ch == "$" and i + 1 < n and line[i + 1] in ("(", "{"):
                paren_depth += 1
                i += 2
                continue
            if paren_depth > 0 and ch in (")", "}"):
                paren_depth -= 1
            elif ch == ":" and paren_depth == 0:
                if i + 1 < n and line[i + 1] == "=":
                    return -1
                if i + 2 < n and line[i + 1 : i + 3] == ":=":
                    return -1
                return i
        i += 1
    return -1


def _find_unquoted_char(text: str, target_ch: str) -> int:
    in_single = False
    in_double = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and in_double and i + 1 < n:
            i += 2
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif not in_single and not in_double:
            if ch == "#" and (i == 0 or text[i - 1].isspace()):
                return -1
            if ch == target_ch:
                return i
        i += 1
    return -1


def _extract_quoted_heredocs(line: str) -> List[Tuple[bool, str]]:
    """Return list of (strip_tabs, delimiter) for quoted heredocs (<<'EOF', <<\"EOF\", <<\\EOF)."""
    if "<<" not in line:
        return []
    heredocs: List[Tuple[bool, str]] = []
    in_single = False
    in_double = False
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if ch == "\\" and in_double and i + 1 < n:
            i += 2
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            i += 1
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            i += 1
            continue
        if not in_single and not in_double:
            if ch == "#" and (i == 0 or line[i - 1].isspace()):
                break
            if ch == "<" and i + 1 < n and line[i + 1] == "<":
                if i + 2 < n and line[i + 2] == "<":
                    i += 3
                    continue
                j = i + 2
                strip_tabs = False
                if j < n and line[j] == "-":
                    strip_tabs = True
                    j += 1
                while j < n and line[j] in " \t":
                    j += 1
                if j >= n:
                    break
                delim_chars: List[str] = []
                quoted = False
                while j < n and line[j] not in " \t;&|<>()\r\n":
                    c = line[j]
                    if c == "'":
                        quoted = True
                        j += 1
                        while j < n and line[j] != "'":
                            delim_chars.append(line[j])
                            j += 1
                        if j < n:
                            j += 1
                    elif c == '"':
                        quoted = True
                        j += 1
                        while j < n and line[j] != '"':
                            if line[j] == "\\" and j + 1 < n:
                                delim_chars.append(line[j + 1])
                                j += 2
                            else:
                                delim_chars.append(line[j])
                                j += 1
                        if j < n:
                            j += 1
                    elif c == "\\" and j + 1 < n:
                        quoted = True
                        delim_chars.append(line[j + 1])
                        j += 2
                    else:
                        delim_chars.append(c)
                        j += 1
                if quoted and delim_chars:
                    heredocs.append((strip_tabs, "".join(delim_chars)))
                i = j
                continue
        i += 1
    return heredocs


def _read_shell_logical_lines_from_pairs(pairs: Sequence[Tuple[int, str]]) -> List[LogicalLine]:
    """Join backslash continuations and skip quoted heredoc bodies preserving 1-based line numbers."""
    out: List[LogicalLine] = []
    i = 0
    n = len(pairs)
    while i < n:
        line_no, line = pairs[i]
        stripped = line.lstrip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        parts = [line]
        j = i
        while _has_odd_trailing_backslashes(pairs[j][1]) and j + 1 < n:
            parts[-1] = parts[-1][:-1]
            j += 1
            parts.append(pairs[j][1].lstrip())
        joined = " ".join(parts)
        out.append(LogicalLine(line=line_no, text=joined))
        i = j + 1

        heredocs = _extract_quoted_heredocs(joined)
        for strip_tabs, delim in heredocs:
            while i < n:
                cand = pairs[i][1]
                check = cand.lstrip("\t") if strip_tabs else cand
                i += 1
                if check == delim:
                    break
    return out


def read_shell_logical_lines(content: str) -> List[LogicalLine]:
    pairs = [(idx + 1, line) for idx, line in enumerate(content.splitlines())]
    return _read_shell_logical_lines_from_pairs(pairs)


def _consume_cmd_subst(text: str, start: int) -> int:
    """Given text[start:start+2] == '$(', return index right after matching ')'."""
    depth = 1
    i = start + 2
    n = len(text)
    in_single = False
    in_double = False
    while i < n and depth > 0:
        ch = text[i]
        if in_single:
            if ch == "'":
                in_single = False
            i += 1
            continue
        if in_double:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                in_double = False
                i += 1
                continue
            if ch == "$" and i + 1 < n and text[i + 1] == "(":
                i = _consume_cmd_subst(text, i)
                continue
            if ch == "`":
                i = _consume_backtick(text, i)
                continue
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "'":
            in_single = True
        elif ch == '"':
            in_double = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "`":
            i = _consume_backtick(text, i)
            continue
        i += 1
    return i


def _consume_brace_subst(text: str, start: int) -> int:
    """Given text[start:start+2] == '${', return index right after matching '}'."""
    depth = 1
    i = start + 2
    n = len(text)
    in_single = False
    in_double = False
    while i < n and depth > 0:
        ch = text[i]
        if in_single:
            if ch == "'":
                in_single = False
            i += 1
            continue
        if in_double:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                in_double = False
            elif ch == "$" and i + 1 < n and text[i + 1] == "(":
                i = _consume_cmd_subst(text, i)
                continue
            elif ch == "$" and i + 1 < n and text[i + 1] == "{":
                depth += 1
                i += 2
                continue
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "'":
            in_single = True
        elif ch == '"':
            in_double = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        elif ch == "$" and i + 1 < n and text[i + 1] == "(":
            i = _consume_cmd_subst(text, i)
            continue
        i += 1
    return i


def _consume_backtick(text: str, start: int) -> int:
    """Given text[start] == '`', return index right after matching '`'."""
    i = start + 1
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "`":
            return i + 1
        i += 1
    return n


def tokenise_shell(line: str) -> List[str]:
    """Tokenise a shell command line into words and separator/redirection tokens."""
    tokens: List[str] = []
    buf: List[str] = []
    has_token = False
    i = 0
    n = len(line)

    def flush() -> None:
        nonlocal has_token
        if has_token:
            tokens.append("".join(buf))
            buf.clear()
            has_token = False

    while i < n:
        ch = line[i]

        if ch in " \t\r":
            flush()
            i += 1
            continue

        if ch == "\n":
            flush()
            tokens.append("\n")
            i += 1
            continue

        if ch == "#" and not has_token:
            nl = line.find("\n", i)
            if nl < 0:
                break
            tokens.append("\n")
            i = nl + 1
            continue

        two = line[i : i + 2]
        three = line[i : i + 3]
        if three in ("<<<", "&>>"):
            flush()
            tokens.append(three)
            i += 3
            continue
        if two in ("&&", "||", "|&", ">>", "<<", ">&", "<&", "&>", ">|"):
            flush()
            tokens.append(two)
            i += 2
            continue
        if ch in (";", "|", "&", "(", ")"):
            flush()
            tokens.append(ch)
            i += 1
            continue
        if ch in (">", "<"):
            if has_token and "".join(buf).isdigit():
                buf.clear()
                has_token = False
            else:
                flush()
            tokens.append(ch)
            i += 1
            continue

        if ch == "'":
            has_token = True
            i += 1
            while i < n and line[i] != "'":
                buf.append(line[i])
                i += 1
            if i < n:
                i += 1
            continue

        if ch == '"':
            has_token = True
            i += 1
            while i < n and line[i] != '"':
                c = line[i]
                if c == "\\" and i + 1 < n and line[i + 1] in ('"', "\\", "$", "`", "\n"):
                    if line[i + 1] != "\n":
                        buf.append(line[i + 1])
                    i += 2
                    continue
                if c == "$" and i + 1 < n and line[i + 1] == "(":
                    end = _consume_cmd_subst(line, i)
                    buf.append(line[i:end])
                    i = end
                    continue
                if c == "$" and i + 1 < n and line[i + 1] == "{":
                    end = _consume_brace_subst(line, i)
                    buf.append(line[i:end])
                    i = end
                    continue
                if c == "`":
                    end = _consume_backtick(line, i)
                    buf.append(line[i:end])
                    i = end
                    continue
                buf.append(c)
                i += 1
            if i < n:
                i += 1
            continue

        if ch == "$" and i + 1 < n and line[i + 1] == "(":
            has_token = True
            end = _consume_cmd_subst(line, i)
            buf.append(line[i:end])
            i = end
            continue

        if ch == "$" and i + 1 < n and line[i + 1] == "{":
            has_token = True
            end = _consume_brace_subst(line, i)
            buf.append(line[i:end])
            i = end
            continue

        if ch == "`":
            has_token = True
            end = _consume_backtick(line, i)
            buf.append(line[i:end])
            i = end
            continue

        if ch == "\\" and i + 1 < n:
            has_token = True
            buf.append(line[i + 1])
            i += 2
            continue

        has_token = True
        buf.append(ch)
        i += 1

    flush()
    return tokens


def _count_unquoted_braces(text: str) -> Tuple[int, int]:
    """Count unquoted '{' and '}' tokens in a shell line (ignoring ${...} and strings/comments)."""
    opens = 0
    closes = 0
    in_single = False
    in_double = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if in_single:
            if ch == "'":
                in_single = False
            i += 1
            continue
        if in_double:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                in_double = False
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "'":
            in_single = True
            i += 1
            continue
        if ch == '"':
            in_double = True
            i += 1
            continue
        if ch == "#" and (i == 0 or text[i - 1].isspace()):
            break
        if ch == "$" and i + 1 < n and text[i + 1] == "{":
            i = _consume_brace_subst(text, i)
            continue
        if ch == "{":
            opens += 1
        elif ch == "}":
            closes += 1
        i += 1
    return opens, closes


def discover_shell_wrappers(logical_lines: Sequence[LogicalLine]) -> ShellWrappers:
    """Detect local shell wrapper functions that forward "$@" or wrap $BLOOD (order-independent)."""
    forwarders: Set[str] = {"run_cmd"}
    blood_wrappers: Dict[str, Tuple[str, List[str]]] = {}
    parsed_fns: List[Tuple[str, List[str]]] = []

    i = 0
    n = len(logical_lines)
    while i < n:
        text = logical_lines[i].text
        hm = SHELL_FN_HEADER_RE.match(text)
        if not hm:
            i += 1
            continue
        fn_name = hm.group(1) or hm.group(2)
        has_open = hm.group(3) is not None
        rest = hm.group(4)

        body_lines: List[str] = []
        depth = 0
        if has_open:
            depth = 1
            o, c = _count_unquoted_braces(rest)
            depth += o - c
            if rest.strip():
                body_lines.append(rest.rstrip("}").strip() if depth <= 0 else rest)
            i += 1
        else:
            i += 1
            while i < n and not logical_lines[i].text.strip():
                i += 1
            if i >= n or not logical_lines[i].text.lstrip().startswith("{"):
                continue
            o, c = _count_unquoted_braces(logical_lines[i].text)
            depth = o - c
            body_lines.append(logical_lines[i].text.lstrip()[1:])
            i += 1

        while i < n and depth > 0:
            cur = logical_lines[i].text
            o, c = _count_unquoted_braces(cur)
            depth += o - c
            body_lines.append(cur)
            i += 1

        parsed_fns.append((fn_name, body_lines))

    changed = True
    while changed:
        changed = False
        for fn_name, body_lines in parsed_fns:
            for bline in body_lines:
                cleaned = bline.strip()
                if not cleaned or cleaned == "}":
                    continue
                if cleaned.endswith("}"):
                    cleaned = cleaned[:-1].strip()
                if not cleaned:
                    continue
                tokens = tokenise_shell(cleaned)
                for cmd in split_shell_commands(tokens, extra_wrappers=forwarders):
                    if not cmd.argv:
                        continue
                    head = cmd.argv[0]
                    if head in ("$@", "$*", "${@}", "${*}"):
                        if fn_name not in forwarders:
                            forwarders.add(fn_name)
                            changed = True
                    elif is_blood_executable(head):
                        prefix_args: List[str] = []
                        forwards_args = False
                        for arg in cmd.argv[1:]:
                            if arg in ("$@", "$*", "${@}", "${*}"):
                                forwards_args = True
                                break
                            prefix_args.append(arg)
                        if forwards_args and fn_name not in blood_wrappers:
                            blood_wrappers[fn_name] = (head, prefix_args)
                            changed = True
                    elif head in blood_wrappers:
                        base_exec, base_prefix = blood_wrappers[head]
                        extra_prefix: List[str] = []
                        forwards_args = False
                        for arg in cmd.argv[1:]:
                            if arg in ("$@", "$*", "${@}", "${*}"):
                                forwards_args = True
                                break
                            extra_prefix.append(arg)
                        if forwards_args and fn_name not in blood_wrappers:
                            blood_wrappers[fn_name] = (base_exec, base_prefix + extra_prefix)
                            changed = True

    return ShellWrappers(forwarders=forwarders, blood_wrappers=blood_wrappers)


def split_shell_commands(
    tokens: Sequence[str],
    extra_wrappers: Optional[Set[str]] = None,
) -> List[ShellCommand]:
    segments: List[List[str]] = []
    cur: List[str] = []
    skip_next = False
    for tok in tokens:
        if skip_next:
            skip_next = False
            continue
        if tok in SHELL_SEPARATORS:
            if cur:
                segments.append(cur)
                cur = []
            continue
        if tok in SHELL_REDIRS:
            skip_next = True
            continue
        cur.append(tok)
    if cur:
        segments.append(cur)

    wrappers = extra_wrappers if extra_wrappers is not None else {"run_cmd"}
    commands: List[ShellCommand] = []
    for seg in segments:
        idx = 0
        n = len(seg)
        while idx < n and seg[idx] in SHELL_KEYWORDS:
            idx += 1

        assignments: List[Tuple[str, str]] = []
        aborted = False
        while idx < n:
            tok = seg[idx]
            am = ASSIGN_RE.match(tok)
            if am:
                assignments.append((am.group(1), am.group(2)))
                idx += 1
                continue

            if tok in ("export", "local", "readonly", "declare", "typeset"):
                idx += 1
                while idx < n and seg[idx].startswith("-") and seg[idx] != "--":
                    idx += 1
                if idx < n and seg[idx] == "--":
                    idx += 1
                while idx < n:
                    am2 = ASSIGN_RE.match(seg[idx])
                    if am2:
                        assignments.append((am2.group(1), am2.group(2)))
                        idx += 1
                    else:
                        break
                aborted = True
                break

            if tok == "env":
                idx += 1
                while idx < n:
                    opt = seg[idx]
                    if opt == "--":
                        idx += 1
                        break
                    if opt in ("-u", "-C", "-S"):
                        idx += 2
                        continue
                    if opt.startswith("-"):
                        idx += 1
                        continue
                    am2 = ASSIGN_RE.match(opt)
                    if am2:
                        assignments.append((am2.group(1), am2.group(2)))
                        idx += 1
                        continue
                    break
                continue

            if tok == "exec":
                idx += 1
                while idx < n:
                    opt = seg[idx]
                    if opt == "--":
                        idx += 1
                        break
                    if opt == "-a":
                        idx += 2
                        continue
                    if opt.startswith("-"):
                        idx += 1
                        continue
                    break
                continue

            if tok == "time":
                idx += 1
                while idx < n:
                    opt = seg[idx]
                    if opt == "--":
                        idx += 1
                        break
                    if opt in ("-f", "-o"):
                        idx += 2
                        continue
                    if opt.startswith("-"):
                        idx += 1
                        continue
                    break
                continue

            if tok == "timeout":
                idx += 1
                while idx < n:
                    opt = seg[idx]
                    if opt == "--":
                        idx += 1
                        break
                    if opt in ("-k", "-s", "--kill-after", "--signal"):
                        idx += 2
                        continue
                    if opt.startswith("-"):
                        idx += 1
                        continue
                    # Consume the duration positional operand.
                    idx += 1
                    break
                continue

            if tok == "command":
                idx += 1
                while idx < n:
                    opt = seg[idx]
                    if opt == "--":
                        idx += 1
                        break
                    if opt in ("-v", "-V"):
                        aborted = True
                        break
                    if opt.startswith("-"):
                        idx += 1
                        continue
                    break
                if aborted:
                    break
                continue

            if tok == "nice":
                idx += 1
                while idx < n:
                    opt = seg[idx]
                    if opt == "--":
                        idx += 1
                        break
                    if opt == "-n":
                        idx += 2
                        continue
                    if opt.startswith("-"):
                        idx += 1
                        continue
                    break
                continue

            if tok == "nohup":
                idx += 1
                if idx < n and seg[idx] == "--":
                    idx += 1
                continue

            if tok in wrappers:
                idx += 1
                if idx < n and seg[idx] == "--":
                    idx += 1
                continue

            break

        argv = [] if aborted else seg[idx:]
        if assignments or argv:
            commands.append(ShellCommand(assignments=assignments, argv=argv))
    return commands


def is_blood_executable(tok: str) -> bool:
    if not tok:
        return False
    if BLOOD_EXEC_VAR_RE.match(tok):
        return True
    base = tok.rsplit("/", 1)[-1]
    return base in ("blood", "blood.sh")


def parse_blood_invocation(
    argv: Sequence[str],
    blood_wrappers: Optional[Dict[str, Tuple[str, List[str]]]] = None,
) -> Optional[Tuple[Optional[str], List[str]]]:
    """If argv invokes blood (or a known blood wrapper), return (subcommand, all_args_after_exe)."""
    if not argv:
        return None
    if is_blood_executable(argv[0]):
        args = list(argv[1:])
    elif blood_wrappers and argv[0] in blood_wrappers:
        _, prefix_args = blood_wrappers[argv[0]]
        args = list(prefix_args) + list(argv[1:])
    else:
        return None

    i = 0
    subcommand: Optional[str] = None
    while i < len(args):
        tok = args[i]
        if tok == "--":
            break
        if tok in BLOOD_GLOBAL_VALUE_FLAGS:
            i += 2
            continue
        if any(tok.startswith(flag + "=") for flag in BLOOD_GLOBAL_VALUE_FLAGS):
            i += 1
            continue
        if tok in BLOOD_GLOBAL_BOOL_FLAGS:
            i += 1
            continue
        if tok.startswith("-"):
            i += 1
            continue
        subcommand = tok
        break
    return subcommand, args


def iter_flag_values(args: Sequence[str], flag_name: str) -> List[str]:
    values: List[str] = []
    prefix = flag_name + "="
    i = 0
    while i < len(args):
        tok = args[i]
        if tok == "--":
            break
        if tok == flag_name:
            if i + 1 < len(args):
                values.append(args[i + 1])
                i += 2
                continue
        elif tok.startswith(prefix):
            values.append(tok[len(prefix) :])
        i += 1
    return values


def find_file_level_test_targets(args: Sequence[str]) -> List[str]:
    """Return positional arguments to `blood test` ending in `.blood`."""
    i = 0
    while i < len(args):
        tok = args[i]
        if tok == "--":
            return []
        if tok in BLOOD_GLOBAL_VALUE_FLAGS:
            i += 2
            continue
        if any(tok.startswith(flag + "=") for flag in BLOOD_GLOBAL_VALUE_FLAGS):
            i += 1
            continue
        if tok in BLOOD_GLOBAL_BOOL_FLAGS:
            i += 1
            continue
        if tok.startswith("-"):
            i += 1
            continue
        if tok == "test":
            i += 1
            break
        return []
    else:
        return []

    value_flags = BLOOD_TEST_VALUE_FLAGS | BLOOD_GLOBAL_VALUE_FLAGS
    end_of_opts = False
    bad: List[str] = []
    while i < len(args):
        tok = args[i]
        if not end_of_opts:
            if tok == "--":
                end_of_opts = True
                i += 1
                continue
            if tok in value_flags:
                i += 2
                continue
            if any(tok.startswith(flag + "=") for flag in value_flags):
                i += 1
                continue
            if tok.startswith("-") and tok != "-":
                i += 1
                continue
        if tok.endswith(".blood"):
            bad.append(tok)
        i += 1
    return bad


def _is_mktemp_expr(val: str) -> bool:
    return bool(MKTEMP_SUB_RE.search(val))


def _references_var(val: str, var_names: Set[str]) -> Optional[str]:
    if not var_names:
        return None
    for m in VAR_EXTRACT_RE.finditer(val):
        name = m.group(1) or m.group(2) or m.group(3)
        if name in var_names:
            return name
    return None


def check_ephemeral_db_value(val: str, mktemp_vars: Set[str]) -> Optional[str]:
    cleaned = _strip_matching_quotes(val)
    if not cleaned:
        return None
    if _is_mktemp_expr(cleaned):
        return f"uses mktemp path '{cleaned}'"
    ref = _references_var(cleaned, mktemp_vars)
    if ref is not None:
        return f"uses mktemp-derived variable '${ref}' in '{cleaned}'"
    if TMP_BLOOD_DB_RE.match(cleaned):
        return f"uses ephemeral temp path '{cleaned}'"
    if CHECKOUT_DB_VAR_RE.match(cleaned):
        return f"uses checkout-local path '{cleaned}'"
    if not cleaned.startswith(("/", "~", "$", "`", "../")) and cleaned != "..":
        return f"uses relative checkout path '{cleaned}'"
    return None


def _check_shell_command(
    relpath: str,
    line_no: int,
    cmd: ShellCommand,
    findings: List[Finding],
    mktemp_vars: Set[str],
    *,
    check_lto: bool,
    check_opt3: bool,
    check_db: bool,
    check_file_test: bool,
    check_vm: bool,
    allow_vm_engine: bool,
    blood_wrappers: Optional[Dict[str, Tuple[str, List[str]]]] = None,
) -> None:
    for var_name, val in cmd.assignments:
        if _is_mktemp_expr(val) or _references_var(val, mktemp_vars) is not None:
            mktemp_vars.add(var_name)
        if check_lto and var_name == "BLOOD_LTO" and _strip_matching_quotes(val) == "full":
            findings.append(
                Finding(
                    relpath=relpath,
                    line=line_no,
                    rule=RULE_NO_FULL_LTO,
                    message="BLOOD_LTO=full is forbidden in dev targets/scripts",
                )
            )
        if check_opt3 and var_name == "BLOOD_OPT" and _strip_matching_quotes(val) == "3":
            findings.append(
                Finding(
                    relpath=relpath,
                    line=line_no,
                    rule=RULE_NO_FULL_LTO,
                    message="BLOOD_OPT=3 is forbidden in fast/smoke/check/dev targets",
                )
            )
        if check_db and var_name == "BLOOD_DB":
            reason = check_ephemeral_db_value(val, mktemp_vars)
            if reason:
                findings.append(
                    Finding(
                        relpath=relpath,
                        line=line_no,
                        rule=RULE_NO_EPHEMERAL_DB,
                        message=f"BLOOD_DB {reason}",
                    )
                )
        if check_vm and var_name == "BLOOD_TEST_VM" and _strip_matching_quotes(val) == "1":
            findings.append(
                Finding(
                    relpath=relpath,
                    line=line_no,
                    rule=RULE_NO_VM_ENGINE,
                    message="BLOOD_TEST_VM=1 is forbidden outside explicit VM verification",
                )
            )

    parsed_blood = parse_blood_invocation(cmd.argv, blood_wrappers=blood_wrappers)
    if parsed_blood is None:
        return
    subcmd, blood_args = parsed_blood

    if check_lto:
        for lto_val in iter_flag_values(blood_args, "--lto"):
            if _strip_matching_quotes(lto_val) == "full":
                findings.append(
                    Finding(
                        relpath=relpath,
                        line=line_no,
                        rule=RULE_NO_FULL_LTO,
                        message="--lto full is forbidden in dev targets/scripts",
                    )
                )

    if check_opt3:
        for opt_val in iter_flag_values(blood_args, "--opt"):
            if _strip_matching_quotes(opt_val) == "3":
                findings.append(
                    Finding(
                        relpath=relpath,
                        line=line_no,
                        rule=RULE_NO_FULL_LTO,
                        message="--opt 3 is forbidden in fast/smoke/check/dev targets",
                    )
                )

    if check_db:
        for db_val in iter_flag_values(blood_args, "--db"):
            reason = check_ephemeral_db_value(db_val, mktemp_vars)
            if reason:
                findings.append(
                    Finding(
                        relpath=relpath,
                        line=line_no,
                        rule=RULE_NO_EPHEMERAL_DB,
                        message=f"blood --db {reason}",
                    )
                )

    if check_file_test and subcmd == "test":
        for bad_target in find_file_level_test_targets(blood_args):
            findings.append(
                Finding(
                    relpath=relpath,
                    line=line_no,
                    rule=RULE_NO_FILE_TEST,
                    message=f"pass package directory instead of file target '{bad_target}' to blood test",
                )
            )

    if check_vm and not allow_vm_engine:
        for eng_val in iter_flag_values(blood_args, "--engine"):
            if _strip_matching_quotes(eng_val) == "vm":
                findings.append(
                    Finding(
                        relpath=relpath,
                        line=line_no,
                        rule=RULE_NO_VM_ENGINE,
                        message="--engine vm is forbidden outside the test-vm Make target",
                    )
                )


def check_makefile(root: Path, findings: List[Finding]) -> None:
    path = root / "Makefile"
    if not path.is_file():
        return
    content = path.read_text(encoding="utf-8")
    parsed = parse_makefile(content)

    top_mktemp_vars: Set[str] = set()
    for line_no, var_name, raw_val in parsed.top_assignments:
        if _is_mktemp_expr(raw_val) or _references_var(raw_val, top_mktemp_vars) is not None:
            top_mktemp_vars.add(var_name)
        if var_name == "BLOOD_LTO" and _strip_matching_quotes(raw_val) == "full":
            findings.append(
                Finding(
                    relpath="Makefile",
                    line=line_no,
                    rule=RULE_NO_FULL_LTO,
                    message="top-level default BLOOD_LTO=full is forbidden (use off/thin for dev)",
                )
            )
        if var_name == "BLOOD_DB":
            reason = check_ephemeral_db_value(raw_val, top_mktemp_vars)
            if reason:
                findings.append(
                    Finding(
                        relpath="Makefile",
                        line=line_no,
                        rule=RULE_NO_EPHEMERAL_DB,
                        message=f"BLOOD_DB {reason}",
                    )
                )
        if var_name == "BLOOD_TEST_VM" and _strip_matching_quotes(raw_val) == "1":
            findings.append(
                Finding(
                    relpath="Makefile",
                    line=line_no,
                    rule=RULE_NO_VM_ENGINE,
                    message="top-level BLOOD_TEST_VM=1 is forbidden",
                )
            )

    recipe_mktemp_vars: Dict[str, Set[str]] = {}
    for recipe in parsed.recipes:
        tgt = recipe.target
        mktemp_vars = recipe_mktemp_vars.setdefault(tgt, set(top_mktemp_vars))
        tokens = tokenise_shell(recipe.expanded)
        commands = split_shell_commands(tokens)
        for cmd in commands:
            _check_shell_command(
                relpath="Makefile",
                line_no=recipe.line,
                cmd=cmd,
                findings=findings,
                mktemp_vars=mktemp_vars,
                check_lto=(tgt in NO_FULL_LTO_TARGETS),
                check_opt3=(tgt in NO_OPT_3_TARGETS),
                check_db=True,
                check_file_test=True,
                check_vm=True,
                allow_vm_engine=(tgt == "test-vm"),
            )


def check_shell_scripts(root: Path, findings: List[Finding]) -> None:
    scripts_dir = root / "scripts"
    if not scripts_dir.is_dir():
        return
    for script in sorted(scripts_dir.glob("*.sh")):
        if not script.is_file():
            continue
        relpath = script.relative_to(root).as_posix()
        content = script.read_text(encoding="utf-8")
        logical_lines = read_shell_logical_lines(content)
        wrappers = discover_shell_wrappers(logical_lines)
        wrapper_names = wrappers.forwarders | set(wrappers.blood_wrappers.keys())

        mktemp_vars: Set[str] = set()
        for lline in logical_lines:
            text = lline.text
            if (
                "blood" not in text
                and "BLOOD" not in text
                and "mktemp" not in text
                and not (mktemp_vars and any(v in text for v in mktemp_vars))
                and not any(w in text for w in wrapper_names)
            ):
                continue
            tokens = tokenise_shell(text)
            for cmd in split_shell_commands(tokens, extra_wrappers=wrappers.forwarders):
                _check_shell_command(
                    relpath=relpath,
                    line_no=lline.line,
                    cmd=cmd,
                    findings=findings,
                    mktemp_vars=mktemp_vars,
                    check_lto=True,
                    check_opt3=False,
                    check_db=True,
                    check_file_test=True,
                    check_vm=True,
                    allow_vm_engine=False,
                    blood_wrappers=wrappers.blood_wrappers,
                )


def _parse_yaml_flow_env_entries(flow_text: str) -> List[Tuple[str, str]]:
    """Parse key: value pairs from a YAML inline flow mapping `{ k1: v1, k2: v2 }`."""
    inner = flow_text.strip()
    if inner.startswith("{"):
        inner = inner[1:]
    if inner.endswith("}"):
        inner = inner[:-1]
    parts: List[str] = []
    buf: List[str] = []
    in_single = False
    in_double = False
    i = 0
    n = len(inner)
    while i < n:
        ch = inner[i]
        if in_single:
            if ch == "'" and i + 1 < n and inner[i + 1] == "'":
                buf.append("''")
                i += 2
                continue
            if ch == "'":
                in_single = False
            buf.append(ch)
            i += 1
            continue
        if in_double:
            if ch == "\\" and i + 1 < n:
                buf.append(inner[i : i + 2])
                i += 2
                continue
            if ch == '"':
                in_double = False
            buf.append(ch)
            i += 1
            continue
        if ch == "'":
            in_single = True
            buf.append(ch)
            i += 1
            continue
        if ch == '"':
            in_double = True
            buf.append(ch)
            i += 1
            continue
        if ch == ",":
            parts.append("".join(buf))
            buf.clear()
            i += 1
            continue
        buf.append(ch)
        i += 1
    if buf:
        parts.append("".join(buf))

    entries: List[Tuple[str, str]] = []
    for part in parts:
        piece = part.strip()
        if not piece:
            continue
        em = YAML_ENV_ENTRY_RE.match(piece)
        if em:
            k = em.group(1)
            v = _strip_matching_quotes(em.group(2).strip())
            entries.append((k, v))
    return entries


def extract_yaml_checks(content: str) -> Tuple[List[LogicalLine], List[Tuple[int, str, str]]]:
    """Return (shell_logical_lines, env_entries) from a GitHub workflow YAML."""
    raw_lines = content.splitlines()
    shell_lines: List[LogicalLine] = []
    env_entries: List[Tuple[int, str, str]] = []

    i = 0
    n = len(raw_lines)
    env_indent: Optional[int] = None

    while i < n:
        line = raw_lines[i]
        line_no = i + 1
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue

        indent = len(line) - len(line.lstrip(" "))

        if env_indent is not None:
            if indent > env_indent:
                em = YAML_ENV_ENTRY_RE.match(line)
                if em:
                    k = em.group(1)
                    v = _strip_matching_quotes(_strip_inline_comment(em.group(2)))
                    env_entries.append((line_no, k, v))
                i += 1
                continue
            env_indent = None

        km = YAML_KEY_RE.match(line)
        if not km:
            i += 1
            continue

        key_indent = len(km.group(1)) + len(km.group(2) or "")
        key = km.group(3)
        rest = km.group(4)

        if key == "env":
            rest_clean = _strip_inline_comment(rest).strip()
            if not rest_clean:
                env_indent = key_indent
                i += 1
            elif rest_clean.startswith("{"):
                flow_parts = [rest_clean]
                j = i + 1
                while not flow_parts[-1].endswith("}") and j < n:
                    nxt_clean = _strip_inline_comment(raw_lines[j]).strip()
                    if nxt_clean:
                        flow_parts.append(nxt_clean)
                    j += 1
                for k, v in _parse_yaml_flow_env_entries(" ".join(flow_parts)):
                    env_entries.append((line_no, k, v))
                i = j
            else:
                i += 1
            continue

        is_cmd_key = key in ("run", "command", "script") or key.endswith("-command")
        if not is_cmd_key:
            i += 1
            continue

        bm = YAML_BLOCK_SCALAR_RE.match(rest.strip())
        if bm:
            style = bm.group(1)
            ind_str = bm.group(3) or bm.group(4) or ""
            explicit_indent = int(ind_str) if ind_str else None

            # Determine YAML block content indentation per YAML 1.2 §8.1.1.1.
            content_indent: Optional[int] = (
                key_indent + explicit_indent if explicit_indent is not None else None
            )
            j = i + 1
            block_raw: List[Tuple[int, int, str]] = []  # (line_no, extra_indent, text_after_content_indent)
            while j < n:
                nxt = raw_lines[j]
                nxt_stripped = nxt.strip()
                if not nxt_stripped:
                    block_raw.append((j + 1, 0, ""))
                    j += 1
                    continue
                nxt_indent = len(nxt) - len(nxt.lstrip(" "))
                if content_indent is None:
                    if nxt_indent <= key_indent:
                        break
                    content_indent = nxt_indent
                if nxt_indent < content_indent or nxt_indent <= key_indent:
                    break
                rel_text = nxt[content_indent:]
                extra_indent = nxt_indent - content_indent
                block_raw.append((j + 1, extra_indent, rel_text))
                j += 1

            while block_raw and block_raw[-1][2] == "":
                block_raw.pop()

            if style == ">":
                # YAML 1.2 §8.1.3 folded scalar: consecutive base-indented lines fold
                # with a single space (so `# comment` + equally-indented line stay one
                # shell comment); blank lines and more-indented lines (extra > 0)
                # preserve line breaks.
                para_start: Optional[int] = None
                para_parts: List[str] = []

                def flush_para() -> None:
                    nonlocal para_start
                    if para_parts and para_start is not None:
                        shell_lines.append(LogicalLine(para_start, " ".join(para_parts)))
                    para_start = None
                    para_parts.clear()

                k = 0
                while k < len(block_raw):
                    b_line, extra, b_text = block_raw[k]
                    b_stripped = b_text.strip()
                    if not b_stripped:
                        flush_para()
                        k += 1
                        continue
                    if extra > 0:
                        flush_para()
                        # Preserve indented block lines as their own shell logical lines.
                        ind_pairs: List[Tuple[int, str]] = []
                        while k < len(block_raw):
                            bl2, ex2, bt2 = block_raw[k]
                            if bt2.strip() and ex2 == 0:
                                break
                            ind_pairs.append((bl2, bt2))
                            k += 1
                        shell_lines.extend(_read_shell_logical_lines_from_pairs(ind_pairs))
                        continue
                    if para_start is None:
                        para_start = b_line
                    para_parts.append(b_stripped)
                    k += 1
                flush_para()
            else:
                lit_pairs = [(bl, bt) for bl, _ex, bt in block_raw]
                shell_lines.extend(_read_shell_logical_lines_from_pairs(lit_pairs))

            i = j
            continue

        inline = _strip_inline_comment(rest).strip()
        if inline:
            shell_lines.append(LogicalLine(line_no, _strip_matching_quotes(inline)))
        i += 1

    return shell_lines, env_entries


def check_workflows(root: Path, findings: List[Finding]) -> None:
    wf_dir = root / ".github" / "workflows"
    if not wf_dir.is_dir():
        return
    files = sorted(
        p for p in wf_dir.iterdir() if p.is_file() and p.suffix in (".yml", ".yaml")
    )
    for wf in files:
        relpath = wf.relative_to(root).as_posix()
        content = wf.read_text(encoding="utf-8")
        shell_lines, env_entries = extract_yaml_checks(content)

        is_release_wf = wf.stem.lower() in ("release", "publish", "dist")
        for line_no, key, val in env_entries:
            if key == "BLOOD_TEST_VM" and val == "1":
                findings.append(
                    Finding(
                        relpath=relpath,
                        line=line_no,
                        rule=RULE_NO_VM_ENGINE,
                        message="BLOOD_TEST_VM=1 in workflow env is forbidden",
                    )
                )
            elif key == "BLOOD_LTO" and val == "full" and not is_release_wf:
                findings.append(
                    Finding(
                        relpath=relpath,
                        line=line_no,
                        rule=RULE_NO_FULL_LTO,
                        message="BLOOD_LTO=full in CI workflow env is forbidden",
                    )
                )
            elif key == "BLOOD_DB":
                bad_db = check_ephemeral_db_value(val, set())
                if bad_db:
                    findings.append(
                        Finding(
                            relpath=relpath,
                            line=line_no,
                            rule=RULE_NO_EPHEMERAL_DB,
                            message=f"forbidden BLOOD_DB in workflow env ({bad_db}): {val}",
                        )
                    )

        wrappers = discover_shell_wrappers(shell_lines)
        mktemp_vars: Set[str] = set()
        for lline in shell_lines:
            tokens = tokenise_shell(lline.text)
            for cmd in split_shell_commands(tokens, extra_wrappers=wrappers.forwarders):
                _check_shell_command(
                    relpath=relpath,
                    line_no=lline.line,
                    cmd=cmd,
                    findings=findings,
                    mktemp_vars=mktemp_vars,
                    check_lto=not is_release_wf,
                    check_opt3=False,
                    check_db=True,
                    check_file_test=True,
                    check_vm=True,
                    allow_vm_engine=False,
                    blood_wrappers=wrappers.blood_wrappers,
                )


def _mask_span(text: str) -> str:
    if "\n" not in text:
        return " " * len(text)
    return NON_NL_RE.sub(lambda mm: " " * len(mm.group(0)), text)


def _fast_mask_repl(match: re.Match[str]) -> str:
    s = match.group(0)
    if "\n" not in s:
        return " " * len(s)
    return NON_NL_RE.sub(lambda mm: " " * len(mm.group(0)), s)


def _is_word_start(text: str, idx: int) -> bool:
    if idx <= 0:
        return True
    prev = text[idx - 1]
    return not (prev.isalnum() or prev == "_")


def _has_real_raw_str(src: str) -> bool:
    for m in RAW_STR_PROBE_RE.finditer(src):
        if _is_word_start(src, m.start()):
            return True
    return False


def _search_word_match(pattern: re.Pattern[str], text: str) -> Optional[re.Match[str]]:
    for m in pattern.finditer(text):
        if _is_word_start(text, m.start()):
            return m
    return None


def _mask_blood_source_full(src: str) -> str:
    """Regex-jumping stateful Blood masker handling nested strings inside `${...}` and `/* */`."""
    n = len(src)
    parts: List[str] = []

    def append_masked(a: int, b: int) -> None:
        if b > a:
            parts.append(_mask_span(src[a:b]))

    def scan_code(start: int, stop_on_rbrace: bool) -> int:
        pat = BLOOD_LEX_INTERP_CODE_RE if stop_on_rbrace else BLOOD_LEX_CODE_RE
        i = start
        brace_depth = 0
        while i < n:
            m = pat.search(src, i)
            if m is None:
                parts.append(src[i:n])
                return n
            ms = m.start()
            me = m.end()
            tok = m.group(0)

            if stop_on_rbrace:
                if tok == "{":
                    parts.append(src[i:me])
                    brace_depth += 1
                    i = me
                    continue
                if tok == "}":
                    if brace_depth == 0:
                        parts.append(src[i:ms])
                        parts.append(" ")
                        return me
                    parts.append(src[i:me])
                    brace_depth -= 1
                    i = me
                    continue

            if tok == "//":
                parts.append(src[i:ms])
                nl = src.find("\n", me)
                end = n if nl < 0 else nl
                parts.append(" " * (end - ms))
                i = end
                continue

            if tok == "/*":
                parts.append(src[i:ms])
                depth = 1
                j = me
                while j < n and depth > 0:
                    nxt_o = src.find("/*", j)
                    nxt_c = src.find("*/", j)
                    if nxt_c < 0:
                        j = n
                        break
                    if 0 <= nxt_o < nxt_c:
                        depth += 1
                        j = nxt_o + 2
                    else:
                        depth -= 1
                        j = nxt_c + 2
                append_masked(ms, j)
                i = j
                continue

            if tok[0] == "r":
                if not _is_word_start(src, ms):
                    # Not a raw string; keep up to `r###`, let loop re-match the `"` next.
                    parts.append(src[i : me - 1])
                    i = me - 1
                    continue
                parts.append(src[i:ms])
                hashes = (me - ms) - 2
                closer = '"' + ("#" * hashes)
                end_idx = src.find(closer, me)
                end = n if end_idx < 0 else end_idx + len(closer)
                append_masked(ms, end)
                i = end
                continue

            if tok[0] == '"':
                parts.append(src[i:ms])
                if tok == '"""':
                    parts.append("   ")
                    i = scan_string(me, triple=True)
                elif len(tok) >= 2:
                    # Complete simple single-line string literal with no `\` or `$`.
                    parts.append(" " * len(tok))
                    i = me
                else:
                    parts.append(" ")
                    i = scan_string(me, triple=False)
                continue

            if tok == "'":
                end_char: Optional[int] = None
                if me < n and src[me] == "\\":
                    if me + 2 < n and src[me + 1] == "'" and src[me + 2] == "'":
                        end_char = me + 3
                    else:
                        j = me + 1
                        limit = min(n, me + 16)
                        while j < limit and src[j] != "\n":
                            if src[j] == "'":
                                end_char = j + 1
                                break
                            j += 1
                elif me + 1 < n and src[me] not in ("\n", "'") and src[me + 1] == "'":
                    end_char = me + 2
                if end_char is not None:
                    parts.append(src[i:ms])
                    parts.append(" " * (end_char - ms))
                    i = end_char
                else:
                    parts.append(src[i:me])
                    i = me
                continue

            parts.append(src[i:me])
            i = me
        return n

    def scan_string(start: int, *, triple: bool) -> int:
        pat = BLOOD_LEX_TRIPLE_STR_RE if triple else BLOOD_LEX_STR_RE
        i = start
        while i < n:
            m = pat.search(src, i)
            if m is None:
                append_masked(i, n)
                return n
            ms = m.start()
            me = m.end()
            tok = m.group(0)
            if tok[0] == "\\":
                append_masked(i, me)
                i = me
                continue
            if tok == "${":
                append_masked(i, me)
                i = scan_code(me, stop_on_rbrace=True)
                continue
            # Closing delimiter (`"` or `"""`).
            append_masked(i, me)
            return me
        return n

    scan_code(0, stop_on_rbrace=False)
    return "".join(parts)


def mask_blood_source(src: str) -> str:
    """Replace Blood comments and string/char literals with spaces, preserving offsets/newlines.

    Executable `${...}` interpolations inside quoted and triple-quoted strings stay unmasked.
    """
    if "/*" in src or "${" in src:
        return _mask_blood_source_full(src)
    if '"""' not in src and not _has_real_raw_str(src):
        return BLOOD_SIMPLE_MASK_RE.sub(_fast_mask_repl, src)
    return BLOOD_FAST_MASK_RE.sub(_fast_mask_repl, src)


def _find_matching_delim(text: str, start: int, open_ch: str, close_ch: str) -> int:
    depth = 1
    pos = start + 1
    find = text.find
    count = text.count
    while depth > 0:
        nxt_close = find(close_ch, pos)
        if nxt_close < 0:
            return -1
        depth += count(open_ch, pos, nxt_close) - 1
        if depth == 0:
            return nxt_close
        pos = nxt_close + 1
    return -1


def _read_blood_string_end(src: str, start: int) -> int:
    """Given src[start] == '"', return index right after matching closing '"'."""
    i = start + 1
    n = len(src)
    while i < n:
        ch = src[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == '"':
            return i + 1
        i += 1
    return -1


def _strip_blood_comments_in_span(text: str) -> str:
    """Strip `//` line comments inside an attribute argument span while keeping strings intact."""
    out: List[str] = []
    i = 0
    n = len(text)
    in_double = False
    while i < n:
        ch = text[i]
        if ch == "\\" and in_double and i + 1 < n:
            out.append(text[i : i + 2])
            i += 2
            continue
        if ch == '"':
            in_double = not in_double
            out.append(ch)
            i += 1
            continue
        if not in_double and ch == "/" and i + 1 < n and text[i + 1] == "/":
            nl = text.find("\n", i + 2)
            if nl < 0:
                break
            out.append("\n")
            i = nl + 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _collect_preceding_tags(src: str, masked: str, test_start: int) -> Set[str]:
    """Parse contiguous `@attr` / `@attr(...)` items immediately preceding `test` on `masked`.

    Never leaks attributes from a preceding non-test item (e.g. `@tag("uncached") fn foo() {}`),
    and cleanly handles multiline `@tag(\n "uncached"\n) test "..."` ending on the `test` line.
    """
    tags: Set[str] = set()
    cur = test_start - 1
    while cur >= 0:
        while cur >= 0 and masked[cur].isspace():
            cur -= 1
        if cur < 0:
            break

        arg_open: Optional[int] = None
        arg_close: Optional[int] = None
        if masked[cur] == ")":
            arg_close = cur
            depth = 1
            j = cur - 1
            while j >= 0 and depth > 0:
                c = masked[j]
                if c == ")":
                    depth += 1
                elif c == "(":
                    depth -= 1
                j -= 1
            if depth != 0:
                break
            arg_open = j + 1
            cur = j
            while cur >= 0 and masked[cur].isspace():
                cur -= 1
            if cur < 0:
                break

        ident_end = cur + 1
        while cur >= 0 and (masked[cur].isalnum() or masked[cur] in ("_", ".")):
            cur -= 1
        ident_start = cur + 1
        if ident_start == ident_end or cur < 0 or masked[cur] != "@":
            break

        attr_name = masked[ident_start:ident_end]
        if attr_name == "tag" and arg_open is not None and arg_close is not None:
            raw_args = _strip_blood_comments_in_span(src[arg_open + 1 : arg_close])
            for qm in QUOTED_STR_RE.finditer(raw_args):
                tags.add(qm.group(1))
        cur -= 1

    return tags


def _is_top_level_fn_prefix(masked: str, start: int) -> bool:
    """Return True if `fn` at `start` is preceded only by visibility/attributes on its decl."""
    cur = start - 1
    while cur >= 0:
        while cur >= 0 and masked[cur].isspace():
            cur -= 1
        if cur < 0:
            return True
        if masked[cur] == ")":
            depth = 1
            j = cur - 1
            while j >= 0 and depth > 0:
                c = masked[j]
                if c == ")":
                    depth += 1
                elif c == "(":
                    depth -= 1
                j -= 1
            if depth != 0:
                return False
            open_p = j + 1
            attr_end = open_p - 1
            while attr_end >= 0 and masked[attr_end].isspace():
                attr_end -= 1
            ident_start = attr_end
            while ident_start >= 0 and (masked[ident_start].isalnum() or masked[ident_start] == "_"):
                ident_start -= 1
            if ident_start >= 0 and masked[ident_start] == "@" and ident_start < attr_end:
                cur = ident_start - 1
                continue
            return False
        if masked[cur].isalnum() or masked[cur] == "_":
            ident_start = cur
            while ident_start >= 0 and (masked[ident_start].isalnum() or masked[ident_start] == "_"):
                ident_start -= 1
            word = masked[ident_start + 1 : cur + 1]
            if ident_start >= 0 and masked[ident_start] == "@":
                cur = ident_start - 1
                continue
            if word in ("pub", "priv"):
                cur = ident_start
                continue
            # Anything else on the same line means this is not a top-level fn decl.
            nl_before = masked.find("\n", cur + 1, start)
            return nl_before >= 0
        # Punctuation (e.g. closing `}` of previous decl on an earlier line).
        nl_before = masked.find("\n", cur + 1, start)
        return nl_before >= 0
    return True


def _parse_top_level_fns(masked: str) -> Dict[str, str]:
    """Return {fn_name: needs_row + body} for top-level free functions in $O(N)$."""
    fns: Dict[str, str] = {}
    n = len(masked)
    last_pos = 0
    brace_depth = 0

    for m in FN_DECL_RE.finditer(masked):
        start = m.start()
        if not _is_word_start(masked, start):
            continue
        brace_depth += masked.count("{", last_pos, start) - masked.count("}", last_pos, start)
        last_pos = start
        if brace_depth != 0:
            continue
        if not _is_top_level_fn_prefix(masked, start):
            continue

        name = m.group(1)
        if "." in name:
            # Skip methods (`Foo.bar`) so receiver method calls do not collide with free fns.
            continue

        open_p = m.end() - 1
        close_p = _find_matching_delim(masked, open_p, "(", ")")
        if close_p < 0:
            continue

        cur = close_p + 1
        sig_parts: List[str] = []
        while cur < n:
            while cur < n and masked[cur].isspace():
                cur += 1
            if cur >= n or masked[cur] == "{":
                break
            if masked.startswith("needs", cur) and (
                cur + 5 == n or not (masked[cur + 5].isalnum() or masked[cur + 5] == "_")
            ):
                cur += 5
                while cur < n and masked[cur].isspace():
                    cur += 1
                if cur < n and masked[cur] == "{":
                    cn = _find_matching_delim(masked, cur, "{", "}")
                    if cn < 0:
                        cur = n
                        break
                    sig_parts.append(masked[cur + 1 : cn])
                    cur = cn + 1
                    continue
            if masked.startswith("fails", cur) and (
                cur + 5 == n or not (masked[cur + 5].isalnum() or masked[cur + 5] == "_")
            ):
                cur += 5
                while cur < n and masked[cur].isspace():
                    cur += 1
                if cur < n and masked[cur] == "{":
                    cf = _find_matching_delim(masked, cur, "{", "}")
                    if cf < 0:
                        cur = n
                        break
                    cur = cf + 1
                    continue
            if masked[cur] == "=":
                cur = n
                break
            cur += 1

        if cur >= n or masked[cur] != "{":
            continue
        close_b = _find_matching_delim(masked, cur, "{", "}")
        if close_b < 0:
            continue
        body = masked[cur + 1 : close_b]
        fns[name] = ("\n".join(sig_parts) + "\n" + body) if sig_parts else body

    return fns


def _direct_uncacheable_reasons(
    region: str,
    body_only: str,
    declared_re: Optional[re.Pattern[str]],
    sorted_services: Sequence[str],
) -> List[str]:
    reasons: List[str] = []
    if "extern" in region and _search_word_match(EXTERN_SERVICE_USE_RE, region):
        reasons.append("extern service")
    if "std." in region:
        sm = _search_word_match(STD_UNCACHEABLE_SVC_RE, region)
        if sm is not None:
            reasons.append(sm.group(0))
    if declared_re is not None and any(name in region for name in sorted_services):
        dm = declared_re.search(region)
        if dm is not None:
            reasons.append(dm.group(0))
    if "now_ns" in body_only and _search_word_match(PERF_NOW_NS_RE, body_only):
        reasons.append("std.perf.now_ns")
    if "fork" in body_only and _search_word_match(FORK_BLOCK_RE, body_only):
        reasons.append("fork {")
    return reasons


def check_uncacheable_tests(root: Path, findings: List[Finding]) -> None:
    blood_files: List[Path] = []
    for sub in ("pkg", "cmd"):
        base = root / sub
        if base.is_dir():
            blood_files.extend(p for p in base.rglob("*.blood") if p.is_file())
    blood_files.sort()

    # Pass 1: read all files grouped by package; collect workspace extern services.
    pkg_files: Dict[str, List[Tuple[str, str]]] = {}
    masked_cache: Dict[str, str] = {}
    declared_services: Set[str] = set()
    pkg_has_tests: Set[str] = set()

    for bf in blood_files:
        relpath = bf.relative_to(root).as_posix()
        parts = relpath.split("/")
        pkg = "/".join(parts[:2]) if len(parts) >= 2 else parts[0]
        src = bf.read_text(encoding="utf-8")
        pkg_files.setdefault(pkg, []).append((relpath, src))
        if 'test' in src and TEST_DECL_RE.search(src):
            pkg_has_tests.add(pkg)
        if "extern" in src and "service" in src and _search_word_match(EXTERN_SERVICE_DECL_RE, src):
            masked = mask_blood_source(src)
            masked_cache[relpath] = masked
            for sm in EXTERN_SERVICE_DECL_RE.finditer(masked):
                if _is_word_start(masked, sm.start()):
                    declared_services.add(sm.group(1))

    sorted_services = sorted(declared_services)
    declared_re: Optional[re.Pattern[str]] = None
    if sorted_services:
        alts = "|".join(re.escape(name) for name in sorted_services)
        declared_re = re.compile(rf"\b(?:{alts})\b")

    pkg_triggers: Tuple[str, ...] = (
        "extern service",
        "std.perf.now_ns",
        "fork {",
        ".Libc",
        ".Host",
        ".FsSys",
        ".ExitCleanup",
    ) + tuple(sorted_services)

    def _file_may_have_uncacheable(src: str) -> bool:
        if any(tok in src for tok in pkg_triggers):
            return True
        if "fork" in src and _search_word_match(FORK_BLOCK_RE, src):
            return True
        if "extern" in src and "service" in src and _search_word_match(EXTERN_SERVICE_USE_RE, src):
            return True
        return False

    # Pass 2: per package with tests, compute intra-package helper call-graph fixed point,
    # then inspect every `test "..."` declaration.
    for pkg, files in pkg_files.items():
        if pkg not in pkg_has_tests:
            continue

        pkg_may_have_uncacheable = any(_file_may_have_uncacheable(src) for _, src in files)

        # Parse top-level functions only in packages that contain at least one uncacheable token.
        pkg_fns: Dict[str, str] = {}
        tainted: Dict[str, Set[str]] = {}
        if pkg_may_have_uncacheable:
            for relpath, src in files:
                if "fn " not in src and "fn\t" not in src:
                    continue
                masked = masked_cache.get(relpath)
                if masked is None:
                    masked = mask_blood_source(src)
                    masked_cache[relpath] = masked
                if "fn " in masked or "fn\t" in masked:
                    pkg_fns.update(_parse_top_level_fns(masked))

            # Seed directly uncacheable helpers, then propagate via frontier fixed point.
            for fn_name, region in pkg_fns.items():
                direct = _direct_uncacheable_reasons(region, region, declared_re, sorted_services)
                if direct:
                    tainted[fn_name] = set(direct)

            frontier = set(tainted.keys())
            while frontier:
                frontier_sorted = sorted(frontier)
                frontier_re = re.compile(
                    r"(?:" + "|".join(re.escape(k) for k in frontier_sorted) + r")\s*(?:<[^>\n]*>)?\s*\("
                )
                next_frontier: Set[str] = set()
                for fn_name, region in pkg_fns.items():
                    if not any(callee in region for callee in frontier_sorted):
                        continue
                    for cm in frontier_re.finditer(region):
                        if not _is_word_start(region, cm.start()):
                            continue
                        if cm.start() > 0 and region[cm.start() - 1] == ".":
                            continue
                        callee = cm.group(0).split("(", 1)[0].split("<", 1)[0].strip()
                        if callee == fn_name:
                            continue
                        cur_set = tainted.setdefault(fn_name, set())
                        before = len(cur_set)
                        cur_set.update(tainted[callee])
                        if len(cur_set) > before:
                            next_frontier.add(fn_name)
                frontier = next_frontier

        tainted_call_re: Optional[re.Pattern[str]] = None
        sorted_tainted = sorted(tainted.keys())
        if sorted_tainted:
            tainted_call_re = re.compile(
                r"(?:" + "|".join(re.escape(k) for k in sorted_tainted) + r")\s*(?:<[^>\n]*>)?\s*\("
            )

        for relpath, src in files:
            if "test" not in src:
                continue
            if not pkg_may_have_uncacheable and "seed" not in src:
                continue
            matches = list(TEST_DECL_RE.finditer(src))
            if not matches:
                continue
            masked = masked_cache.get(relpath)
            if masked is None:
                masked = mask_blood_source(src)
                masked_cache[relpath] = masked

            n = len(src)
            last_off = 0
            cur_line = 1

            for m in matches:
                if not _is_word_start(src, m.start()):
                    continue
                if masked[m.start()] != "t":
                    continue
                if m.start() > 0 and src[m.start() - 1] == ".":
                    continue
                pos = m.end() - 1
                name_end = _read_blood_string_end(src, pos)
                if name_end < 0:
                    continue
                test_name = src[pos + 1 : name_end - 1]
                cur = name_end
                while cur < n and masked[cur].isspace():
                    cur += 1

                params = ""
                if cur < n and masked[cur] == "(":
                    close_p = _find_matching_delim(masked, cur, "(", ")")
                    if close_p < 0:
                        continue
                    params = masked[cur : close_p + 1]
                    cur = close_p + 1
                    while cur < n and masked[cur].isspace():
                        cur += 1

                needs_row = ""
                if masked.startswith("needs", cur) and (
                    cur + 5 == n or not (masked[cur + 5].isalnum() or masked[cur + 5] == "_")
                ):
                    cur += 5
                    while cur < n and masked[cur].isspace():
                        cur += 1
                    if cur < n and masked[cur] == "{":
                        close_n = _find_matching_delim(masked, cur, "{", "}")
                        if close_n < 0:
                            continue
                        needs_row = masked[cur + 1 : close_n]
                        cur = close_n + 1
                        while cur < n and masked[cur].isspace():
                            cur += 1

                if cur >= n or masked[cur] != "{":
                    continue

                cur_line += src.count("\n", last_off, m.start())
                last_off = m.start()
                test_line = cur_line
                tags = _collect_preceding_tags(src, masked, m.start())

                if "fuzz" in tags:
                    continue

                if "seed" in params and _search_word_match(SEED_PARAM_RE, params):
                    findings.append(
                        Finding(
                            relpath=relpath,
                            line=test_line,
                            rule=RULE_TAG_UNCACHEABLE,
                            message=f'fuzz test "{test_name}" (seed: u64) requires @tag("fuzz")',
                        )
                    )
                    continue

                if "uncached" in tags:
                    continue

                close_b = _find_matching_delim(masked, cur, "{", "}")
                if close_b < 0:
                    continue
                body = masked[cur + 1 : close_b]
                check_region = body if not needs_row else (needs_row + "\n" + body)
                reasons = _direct_uncacheable_reasons(
                    check_region, body, declared_re, sorted_services
                )

                if tainted_call_re is not None:
                    for hm in tainted_call_re.finditer(body):
                        if not _is_word_start(body, hm.start()):
                            continue
                        if hm.start() > 0 and body[hm.start() - 1] == ".":
                            continue
                        callee = hm.group(0).split("(", 1)[0].split("<", 1)[0].strip()
                        why = ", ".join(sorted(tainted[callee]))
                        reasons.append(f"helper {callee}() ({why})")
                        break

                if reasons:
                    joined_reasons = ", ".join(reasons)
                    findings.append(
                        Finding(
                            relpath=relpath,
                            line=test_line,
                            rule=RULE_TAG_UNCACHEABLE,
                            message=(
                                f'test "{test_name}" uses {joined_reasons}; '
                                'requires @tag("uncached") or @tag("fuzz")'
                            ),
                        )
                    )


def check_lint_allowlist(root: Path, findings: List[Finding]) -> None:
    path = root / "blood-lint.json"
    if not path.exists() and not path.is_symlink():
        return
    import json

    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        findings.append(
            Finding(
                relpath="blood-lint.json",
                line=1,
                rule=RULE_NO_LINT_ALLOWLIST,
                message=f"failed to read blood-lint.json: {exc}",
            )
        )
        return

    def _reject_dup_keys(pairs: List[Tuple[str, object]]) -> Dict[str, object]:
        obj: Dict[str, object] = {}
        for k, v in pairs:
            if k in obj:
                raise ValueError(f"duplicate JSON key {k!r}")
            obj[k] = v
        return obj

    def _reject_constant(tok: str) -> object:
        raise ValueError(f"non-standard JSON constant {tok!r}")

    try:
        data = json.loads(
            raw,
            object_pairs_hook=_reject_dup_keys,
            parse_constant=_reject_constant,
        )
    except json.JSONDecodeError as exc:
        findings.append(
            Finding(
                relpath="blood-lint.json",
                line=exc.lineno or 1,
                rule=RULE_NO_LINT_ALLOWLIST,
                message=f"invalid JSON: {exc.msg}",
            )
        )
        return
    except ValueError as exc:
        findings.append(
            Finding(
                relpath="blood-lint.json",
                line=1,
                rule=RULE_NO_LINT_ALLOWLIST,
                message=f"invalid JSON: {exc}",
            )
        )
        return

    if not isinstance(data, dict):
        findings.append(
            Finding(
                relpath="blood-lint.json",
                line=1,
                rule=RULE_NO_LINT_ALLOWLIST,
                message="blood-lint.json root must be a JSON object",
            )
        )
        return

    if "allow" in data:
        allow_val = data["allow"]
        if not isinstance(allow_val, list) or len(allow_val) != 0:
            allow_line = 1
            for idx, line in enumerate(raw.splitlines(), start=1):
                if '"allow"' in line:
                    allow_line = idx
                    break
            findings.append(
                Finding(
                    relpath="blood-lint.json",
                    line=allow_line,
                    rule=RULE_NO_LINT_ALLOWLIST,
                    message=f'"allow" must be an empty list [], got {allow_val!r}',
                )
            )


def _load_strict_json_object(path: Path, relpath: str, rule: str, findings: List[Finding]) -> Optional[Dict[str, object]]:
    import json

    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        findings.append(Finding(relpath=relpath, line=1, rule=rule, message=f"failed to read {relpath}: {exc}"))
        return None

    def _reject_dup_keys(pairs: List[Tuple[str, object]]) -> Dict[str, object]:
        obj: Dict[str, object] = {}
        for k, v in pairs:
            if k in obj:
                raise ValueError(f"duplicate JSON key {k!r}")
            obj[k] = v
        return obj

    def _reject_constant(tok: str) -> object:
        raise ValueError(f"non-standard JSON constant {tok!r}")

    try:
        data = json.loads(
            raw,
            object_pairs_hook=_reject_dup_keys,
            parse_constant=_reject_constant,
        )
    except json.JSONDecodeError as exc:
        findings.append(Finding(relpath=relpath, line=exc.lineno or 1, rule=rule, message=f"invalid JSON: {exc.msg}"))
        return None
    except ValueError as exc:
        findings.append(Finding(relpath=relpath, line=1, rule=rule, message=f"invalid JSON: {exc}"))
        return None

    if not isinstance(data, dict):
        findings.append(Finding(relpath=relpath, line=1, rule=rule, message=f"{relpath} root must be a JSON object"))
        return None
    return data


def check_file_size_ratchet(root: Path, findings: List[Finding]) -> None:
    owed_path = root / FILE_SIZE_OWED_REL
    owed: Dict[str, int] = {}
    if owed_path.exists() or owed_path.is_symlink():
        data = _load_strict_json_object(owed_path, FILE_SIZE_OWED_REL, RULE_FILE_SIZE_RATCHET, findings)
        if data is None:
            return
        for key, val in data.items():
            if not isinstance(val, int) or isinstance(val, bool) or val <= FILE_SIZE_CAP:
                findings.append(
                    Finding(
                        relpath=FILE_SIZE_OWED_REL,
                        line=1,
                        rule=RULE_FILE_SIZE_RATCHET,
                        message=f"ceiling for {key!r} must be an integer > {FILE_SIZE_CAP}, got {val!r}",
                    )
                )
                continue
            owed[key] = val

    skip_dirs = {".git", "upstream", "build", ".cache", "target"}
    for p in sorted(root.rglob("*.blood")):
        if any(part in skip_dirs for part in p.parts):
            continue
        rel = p.relative_to(root).as_posix()
        lines = p.read_bytes().count(b"\n")
        cap = owed.get(rel, FILE_SIZE_CAP)
        if lines > cap:
            if rel in owed:
                msg = f"{rel} has {lines} lines (owed ceiling {cap}; oversized files may only shrink)"
            else:
                msg = f"{rel} has {lines} lines (new file cap {FILE_SIZE_CAP})"
            findings.append(Finding(relpath=rel, line=1, rule=RULE_FILE_SIZE_RATCHET, message=msg))


def check_agents_docs(root: Path, findings: List[Finding]) -> None:
    path = root / "AGENTS.md"
    if not path.is_file():
        findings.append(
            Finding(
                relpath="AGENTS.md",
                line=1,
                rule=RULE_AGENTS_DOCS_SYNC,
                message="AGENTS.md is missing",
            )
        )
        return
    content = path.read_text(encoding="utf-8")
    for needle, pattern in REQUIRED_AGENTS_DOC_RES:
        if pattern.search(content) is None:
            findings.append(
                Finding(
                    relpath="AGENTS.md",
                    line=1,
                    rule=RULE_AGENTS_DOCS_SYNC,
                    message=f"AGENTS.md must document '{needle}'",
                )
            )


def run_checks(root: Path) -> List[Finding]:
    findings: List[Finding] = []
    check_makefile(root, findings)
    check_shell_scripts(root, findings)
    check_workflows(root, findings)
    check_uncacheable_tests(root, findings)
    check_lint_allowlist(root, findings)
    check_file_size_ratchet(root, findings)
    check_agents_docs(root, findings)
    return findings


def _write_fixture(base: Path, files: Dict[str, str]) -> Path:
    for rel, content in files.items():
        target = base / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return base


def _clean_fixture_files() -> Dict[str, str]:
    return {
        "Makefile": (
            "BLOOD ?= $(HOME)/.blood/bin/blood\n"
            "BLOOD_OPT ?= 2\n"
            "BLOOD_LTO ?= off\n"
            "BLOOD_DB ?= $(XDG_CACHE_HOME)/cradle/db\n"
            "\n"
            "define EMBED_JS\n"
            "const msg = \"it's broken;\n"
            "blood test pkg/core/fake.blood --lto full --engine vm\n"
            "endef\n"
            "\n"
            "fast:\n"
            '\t@BLOOD="$(BLOOD)" bash scripts/check-tier.sh fast\n'
            "\n"
            "smoke:\n"
            '\t@BLOOD="$(BLOOD)" bash scripts/check-tier.sh smoke\n'
            "\n"
            "check:\n"
            '\t"$(BLOOD)" --self-profile --db /var/cache/blood test pkg/core\n'
            "\n"
            "test-vm:\n"
            '\t"$(BLOOD)" test --engine vm\n'
            "\n"
            "build-dev:\n"
            '\t"$(BLOOD)" build --dev cradle.main -o cradle\n'
            "\n"
            "build:\n"
            '\t"$(BLOOD)" build --release --opt $(BLOOD_OPT) --lto $(BLOOD_LTO) cradle.main -o cradle\n'
            "\n"
            "build-dist:\n"
            '\t"$(BLOOD)" build --release --opt 3 --lto full cradle.main -o cradle\n'
            "\n"
            "pre-push:\n"
            '\t"$(BLOOD)" build --release --opt 3 --lto full cradle.main -o cradle\n'
        ),
        "scripts/ok.sh": (
            "#!/usr/bin/env bash\n"
            "# blood test pkg/core/comment.blood --lto full --engine vm\n"
            "cat <<'EOF'\n"
            "blood test pkg/core/heredoc.blood --engine vm --lto full\n"
            'BLOOD_DB="/tmp/blood-db-heredoc"\n'
            "EOF\n"
            'export BLOOD_DB="$HOME/.cache/blood"\n'
            'STAGE="$(mktemp -d)"\n'
            'rm -rf "$STAGE"\n'
            'command -v blood >/dev/null 2>&1\n'
            '"./scripts/blood.sh" test --skip-tag fuzz -k "pkg/core/foo.blood" pkg/core\n'
        ),
        ".github/workflows/ci.yml": (
            "name: CI\n"
            "jobs:\n"
            "  check:\n"
            "    env:\n"
            '      BLOOD_TEST_VM: "0"\n'
            "    with:\n"
            "      linux-command: |\n"
            "        # blood test --engine vm pkg/core\n"
            "        blood check --all-errors\n"
            "        blood test --release -k cradle_core.\n"
            "    steps:\n"
            "      - run: >-\n"
            "          # blood test --engine vm\n"
            "          blood test pkg/core\n"
        ),
        "pkg/providers/runner.blood": (
            "pub shareable extern service RenameNoClobberSys {\n"
            "    fn rename() -> i32\n"
            "}\n"
        ),
        "pkg/core/diff_exports.blood": (
            '@tag("uncached")\n'
            'test "uses declared service" {\n'
            "    provide { cradle_providers.RenameNoClobberSys } {}\n"
            "}\n"
            "\n"
            '@tag("fuzz")\n'
            'test "fuzz prop"(seed: u64) {\n'
            "    let _ = seed\n"
            "}\n"
            "\n"
            'test "comments and strings only" {\n'
            "    // fork { std.perf.now_ns extern service RenameNoClobberSys std.os.Libc\n"
            '    let s1 = "fork { std.perf.now_ns extern service RenameNoClobberSys std.os.Libc"\n'
            '    let s1b = "\\${fork { 1 }} \\${std.perf.now_ns()}"\n'
            '    let s2 = r"fork { RenameNoClobberSys ${std.perf.now_ns()}"\n'
            '    let s3 = r#"{"k": "std.perf.now_ns extern service ${fork { 1 }}"}"#\n'
            '    let s4 = """\n'
            "fork { std.perf.now_ns RenameNoClobberSys\n"
            '"""\n'
            "    let c1 = '{'\n"
            "    let c2 = '\\''\n"
            "    let bar = 1\n"
            "    let _ = (s1, s1b, s2, s3, s4, c1, c2, bar)\n"
            "}\n"
        ),
        "blood-lint.json": '{"allow": []}\n',
        "AGENTS.md": (
            "# Agent docs\n"
            "- `make fast`\n"
            "- `make smoke`\n"
            "- `make check`\n"
            "- `make pre-push`\n"
            "- `make hygiene`\n"
            "- `scripts/check-dev-hygiene.py`\n"
        ),
    }


def _assert(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def _run_fixture(files: Dict[str, str]) -> List[Finding]:
    import shutil
    import tempfile

    tmp = Path(tempfile.mkdtemp(prefix="cradle-hygiene-selftest-"))
    try:
        _write_fixture(tmp, files)
        return run_checks(tmp)
    finally:
        if tmp.exists():
            shutil.rmtree(tmp)


def run_self_test() -> int:
    start = time.perf_counter()
    cases = 0

    def check_case(name: str, files: Dict[str, str], expected_check) -> None:
        nonlocal cases
        cases += 1
        findings = _run_fixture(files)
        try:
            expected_check(findings)
        except AssertionError as exc:
            details = "\n".join(f"  {f.format()}" for f in findings) or "  (no findings)"
            raise AssertionError(f"self-test '{name}' failed: {exc}\nFindings:\n{details}") from exc

    # 1. Clean fixture (also covers uninvoked define/endef, quoted heredoc, YAML comments,
    #    test-vm, build-dist, comments/strings/raw strings/escaped interp/triple quotes/char literals).
    check_case(
        "clean-fixture",
        _clean_fixture_files(),
        lambda fs: _assert(len(fs) == 0, f"expected 0 findings, got {len(fs)}"),
    )

    # 2. Rule 1: no-full-lto-in-dev via direct --lto full, top-level BLOOD_LTO ?= full / = full,
    #    --opt 3, scripts/*.sh.
    f1 = _clean_fixture_files()
    f1["Makefile"] = (
        "BLOOD_LTO ?= full\n"
        "build-dev:\n"
        '\t"$(BLOOD)" build \\\n'
        "\t\t--dev --opt 3 cradle.main\n"
        "build:\n"
        '\t"$(BLOOD)" build --release --lto $(BLOOD_LTO) cradle.main\n'
        "smoke:\n"
        '\t"$(BLOOD)" build --lto=full cradle.main\n'
    )
    f1["scripts/bad.sh"] = 'blood build --release --lto full cradle.main\n'
    check_case(
        "no-full-lto-in-dev",
        f1,
        lambda fs: _assert(
            sorted((f.relpath, f.line, f.rule) for f in fs)
            == [
                ("Makefile", 1, RULE_NO_FULL_LTO),
                ("Makefile", 3, RULE_NO_FULL_LTO),
                ("Makefile", 6, RULE_NO_FULL_LTO),
                ("Makefile", 8, RULE_NO_FULL_LTO),
                ("scripts/bad.sh", 1, RULE_NO_FULL_LTO),
            ],
            f"unexpected findings: {fs}",
        ),
    )

    # 2b. Standalone global Make default BLOOD_LTO = full and export BLOOD_DB=...
    f1b = _clean_fixture_files()
    f1b["Makefile"] = (
        "BLOOD_LTO = full\n"
        "export BLOOD_DB = /tmp/blood-db-exported\n"
        "fast:\n"
        '\t@echo ok\n'
    )
    check_case(
        "make-global-lto-and-export-db",
        f1b,
        lambda fs: _assert(
            sorted((f.relpath, f.line, f.rule) for f in fs)
            == [
                ("Makefile", 1, RULE_NO_FULL_LTO),
                ("Makefile", 2, RULE_NO_EPHEMERAL_DB),
            ],
            f"unexpected findings: {fs}",
        ),
    )

    # 3. Rule 2: no-ephemeral-blood-db (mktemp, $STAGE, /tmp/blood-db-*, TMPDIR, $(pwd), $PWD, relative).
    f2 = _clean_fixture_files()
    f2["Makefile"] = (
        "BLOOD_DB := $(CURDIR)/.blood-db\n"
        "check:\n"
        '\tBLOOD_DB=".store" "$(BLOOD)" test pkg/core\n'
        '\tBLOOD_DB="./target/db" "$(BLOOD)" test pkg/core\n'
        '\tBLOOD_DB="target/blood-db" "$(BLOOD)" test pkg/core\n'
        '\tBLOOD_DB="$$PWD/db" "$(BLOOD)" test pkg/core\n'
        '\tBLOOD_DB="$${PWD}/db" "$(BLOOD)" test pkg/core\n'
        '\tBLOOD_DB="$$(pwd)/.store" "$(BLOOD)" test pkg/core\n'
        '\tBLOOD_DB="$${TMPDIR:-/tmp}/blood-db-make" "$(BLOOD)" test pkg/core\n'
    )
    f2["scripts/bad_db.sh"] = (
        'STAGE="$(mktemp -d)"\n'
        'export BLOOD_DB="$STAGE/db"\n'
        'BLOOD_DB="$(mktemp -d)/direct" blood test pkg/core\n'
        'BLOOD_DB="/tmp/blood-db-123" blood test pkg/core\n'
        'blood --db "${TMPDIR:-/tmp}/blood-db-xyz" test pkg/core\n'
        'blood --db="`mktemp -d`/bt" test pkg/core\n'
        'BLOOD_DB="$(pwd)/.store" blood test pkg/core\n'
    )
    check_case(
        "no-ephemeral-blood-db",
        f2,
        lambda fs: _assert(
            all(f.rule == RULE_NO_EPHEMERAL_DB for f in fs)
            and sorted((f.relpath, f.line) for f in fs)
            == [
                ("Makefile", 1),
                ("Makefile", 3),
                ("Makefile", 4),
                ("Makefile", 5),
                ("Makefile", 6),
                ("Makefile", 7),
                ("Makefile", 8),
                ("Makefile", 9),
                ("scripts/bad_db.sh", 2),
                ("scripts/bad_db.sh", 3),
                ("scripts/bad_db.sh", 4),
                ("scripts/bad_db.sh", 5),
                ("scripts/bad_db.sh", 6),
                ("scripts/bad_db.sh", 7),
            ],
            f"unexpected findings: {fs}",
        ),
    )

    # 4. Rule 3: no-file-level-blood-test (Makefile prefixes/wrappers/global flags/continuations,
    #    scripts/*.sh, YAML run: & linux-command: block scalar).
    f3 = _clean_fixture_files()
    f3["Makefile"] = (
        "test-dev:\n"
        '\t@-env FOO=1 exec time "$(BLOOD)" \\\n'
        "\t\t--self-profile --db /var/cache/blood test --skip-tag fuzz pkg/core/a.blood\n"
    )
    f3["scripts/bad_test.sh"] = (
        '"./scripts/blood.sh" test -- pkg/core/*.blood\n'
        "blood test --tag fast pkg/core\n"
    )
    f3[".github/workflows/ci.yml"] = (
        "name: CI\n"
        "jobs:\n"
        "  check:\n"
        "    with:\n"
        "      linux-command: |\n"
        "        blood test pkg/core/one.blood\n"
        "      macos-command: >-\n"
        "        blood\n"
        "        test pkg/core/two.blood\n"
        "    steps:\n"
        "      - run: blood test pkg/core/three.blood\n"
    )
    check_case(
        "no-file-level-blood-test",
        f3,
        lambda fs: _assert(
            all(f.rule == RULE_NO_FILE_TEST for f in fs)
            and sorted((f.relpath, f.line) for f in fs)
            == [
                (".github/workflows/ci.yml", 6),
                (".github/workflows/ci.yml", 8),
                (".github/workflows/ci.yml", 11),
                ("Makefile", 2),
                ("scripts/bad_test.sh", 1),
            ],
            f"unexpected findings: {fs}",
        ),
    )

    # 5. Rule 4: no-vm-engine-on-sim-pkgs (Make top-level & non-test-vm, script, YAML run/cmd/env).
    f4 = _clean_fixture_files()
    f4["Makefile"] = (
        "BLOOD_TEST_VM = 1\n"
        "test-vm:\n"
        '\t"$(BLOOD)" test --engine vm\n'
        "test-dev:\n"
        '\t"$(BLOOD)" test --engine=vm\n'
    )
    f4["scripts/bad_vm.sh"] = (
        "BLOOD_TEST_VM=1 bash scripts/other.sh\n"
        "blood test --engine vm pkg/core\n"
    )
    f4[".github/workflows/ci.yml"] = (
        "name: CI\n"
        "jobs:\n"
        "  check:\n"
        "    env:\n"
        "      BLOOD_TEST_VM: 1\n"
        "    with:\n"
        "      linux-command: |\n"
        "        blood test --engine=vm\n"
        "    steps:\n"
        "      - env:\n"
        '          BLOOD_TEST_VM: "1"\n'
        "        run: echo ok\n"
    )
    check_case(
        "no-vm-engine-on-sim-pkgs",
        f4,
        lambda fs: _assert(
            all(f.rule == RULE_NO_VM_ENGINE for f in fs)
            and sorted((f.relpath, f.line) for f in fs)
            == [
                (".github/workflows/ci.yml", 5),
                (".github/workflows/ci.yml", 8),
                (".github/workflows/ci.yml", 11),
                ("Makefile", 1),
                ("Makefile", 5),
                ("scripts/bad_vm.sh", 1),
                ("scripts/bad_vm.sh", 2),
            ],
            f"unexpected findings: {fs}",
        ),
    )

    # 6. Rule 5: tag-uncacheable-tests in non-*_tests.blood files, std.os.Libc, and transitive helpers.
    f5 = _clean_fixture_files()
    f5["cmd/cradle/main.blood"] = (
        "priv fn leaf_fork() {\n"
        "    let _ = fork { 1 }\n"
        "}\n"
        "priv fn mid_helper() {\n"
        "    leaf_fork()\n"
        "}\n"
        "\n"
        'test "untagged fuzz"(seed: u64) {\n'
        "    let _ = seed\n"
        "}\n"
        "\n"
        '@tag("uncached")\n'
        'test "fuzz needs fuzz tag not uncached"(seed: u64) {\n'
        "    let _ = seed\n"
        "}\n"
        "\n"
        'test "untagged fork" {\n'
        "    let _ = fork { 1 }\n"
        "}\n"
        "\n"
        'test "untagged perf" {\n'
        "    let _ = std.perf.now_ns()\n"
        "}\n"
        "\n"
        'test "untagged extern svc" {\n'
        "    provide { cradle_providers.RenameNoClobberSys } {}\n"
        "}\n"
        "\n"
        'test "untagged std libc" {\n'
        "    provide { std.os.Libc } {}\n"
        "}\n"
        "\n"
        'test "untagged transitive helper" {\n'
        "    mid_helper()\n"
        "}\n"
        "\n"
        'test "untagged inline extern service" {\n'
        "    extern service LocalSys { fn go() }\n"
        "}\n"
    )
    check_case(
        "tag-uncacheable-tests-and-helpers",
        f5,
        lambda fs: _assert(
            all(f.rule == RULE_TAG_UNCACHEABLE for f in fs)
            and sorted((f.relpath, f.line) for f in fs)
            == [
                ("cmd/cradle/main.blood", 8),
                ("cmd/cradle/main.blood", 13),
                ("cmd/cradle/main.blood", 17),
                ("cmd/cradle/main.blood", 21),
                ("cmd/cradle/main.blood", 25),
                ("cmd/cradle/main.blood", 29),
                ("cmd/cradle/main.blood", 33),
                ("cmd/cradle/main.blood", 37),
            ],
            f"unexpected findings: {fs}",
        ),
    )

    # 7. M1 Blood parser edge cases: `${...}` interpolation (including nested quotes),
    #    non-test inline attr non-leakage, multiline `@tag(...) test "..."` on same line,
    #    identifier ending in `r` before `"`, and commented-out `// @tag("uncached")`.
    f5b = _clean_fixture_files()
    f5b["pkg/core/m1_edges.blood"] = (
        "@tag(\n"
        '    "uncached"\n'
        ') test "multiline ending on test line ok" {\n'
        "    let _ = fork { 1 }\n"
        "}\n"
        "\n"
        '@tag("uncached") priv fn helper_not_a_test() { () }\n'
        'test "must not inherit inline helper tag" {\n'
        "    let _ = fork { 2 }\n"
        "}\n"
        "\n"
        'test "interp perf and fork" {\n'
        '    let _ = "ts=${std.perf.now_ns()}"\n'
        "}\n"
        "\n"
        'test "interp nested quotes fork" {\n'
        '    let _ = "x=${foo("bar") + fork { 1 }}"\n'
        "}\n"
        "\n"
        'test "raw edge" {\n'
        '    let _ = bar"x"\n'
        "    let _ = fork { 1 }\n"
        '    let _ = "end"\n'
        "}\n"
        "\n"
        '@timeout(ms: 500) // @tag("uncached") commented out\n'
        'test "commented tag must still fail" {\n'
        "    let _ = fork { 2 }\n"
        "}\n"
        "\n"
        '// @tag("uncached")\n'
        'test "standalone commented tag must still fail" {\n'
        "    let _ = fork { 3 }\n"
        "}\n"
    )
    check_case(
        "m1-blood-parser-edges",
        f5b,
        lambda fs: _assert(
            [(f.relpath, f.line, f.rule) for f in fs]
            == [
                ("pkg/core/m1_edges.blood", 8, RULE_TAG_UNCACHEABLE),
                ("pkg/core/m1_edges.blood", 12, RULE_TAG_UNCACHEABLE),
                ("pkg/core/m1_edges.blood", 16, RULE_TAG_UNCACHEABLE),
                ("pkg/core/m1_edges.blood", 20, RULE_TAG_UNCACHEABLE),
                ("pkg/core/m1_edges.blood", 27, RULE_TAG_UNCACHEABLE),
                ("pkg/core/m1_edges.blood", 32, RULE_TAG_UNCACHEABLE),
            ],
            f"unexpected findings: {fs}",
        ),
    )

    # 8. B2: run_cmd (including conditional `if run_cmd`) and custom shell wrapper functions.
    f_b2 = _clean_fixture_files()
    f_b2["scripts/tier_bad.sh"] = (
        "#!/usr/bin/env bash\n"
        "run_cmd() {\n"
        '    "$@"\n'
        "}\n"
        "my_exec() {\n"
        '    exec "$@"\n'
        "}\n"
        "run_blood() {\n"
        '    "$BLOOD" "$@"\n'
        "}\n"
        'run_cmd "$BLOOD" test --engine vm pkg/core/a.blood\n'
        'run_cmd "$BLOOD" build --lto full cradle.main\n'
        'run_cmd "$BLOOD" --db /tmp/blood-db-wrap test pkg/core\n'
        'my_exec "$BLOOD" test --engine=vm pkg/core/b.blood\n'
        "run_blood test pkg/core/c.blood\n"
        'if run_cmd "$BLOOD" test --engine vm pkg/core/d.blood; then echo ok; fi\n'
    )
    check_case(
        "b2-run-cmd-and-wrappers",
        f_b2,
        lambda fs: _assert(
            sorted((f.relpath, f.line, f.rule) for f in fs)
            == [
                ("scripts/tier_bad.sh", 11, RULE_NO_FILE_TEST),
                ("scripts/tier_bad.sh", 11, RULE_NO_VM_ENGINE),
                ("scripts/tier_bad.sh", 12, RULE_NO_FULL_LTO),
                ("scripts/tier_bad.sh", 13, RULE_NO_EPHEMERAL_DB),
                ("scripts/tier_bad.sh", 14, RULE_NO_FILE_TEST),
                ("scripts/tier_bad.sh", 14, RULE_NO_VM_ENGINE),
                ("scripts/tier_bad.sh", 15, RULE_NO_FILE_TEST),
                ("scripts/tier_bad.sh", 16, RULE_NO_FILE_TEST),
                ("scripts/tier_bad.sh", 16, RULE_NO_VM_ENGINE),
            ],
            f"unexpected findings: {fs}",
        ),
    )

    # 9. M2: Make invoked `define` macros, target-specific vars (`fast: BLOOD_LTO=full`,
    #    `dev: BLOOD_OPT=3`), quoted heredocs (<<'EOF', <<"EOF", <<\EOF, <<-'EOF').
    f_m2 = _clean_fixture_files()
    f_m2["Makefile"] = (
        "BLOOD ?= $(HOME)/.blood/bin/blood\n"
        "define RUN_BAD\n"
        '"$(BLOOD)" build --release --lto full $(1)\n'
        "endef\n"
        "define UNUSED_JS\n"
        "const s = \"it's not shell\";\n"
        "blood test pkg/core/unused.blood --lto full --engine vm\n"
        "endef\n"
        "fast: BLOOD_LTO=full\n"
        "dev: BLOOD_OPT=3\n"
        "check:\n"
        "\t$(call RUN_BAD,cradle.main)\n"
    )
    f_m2["scripts/heredoc_ok.sh"] = (
        "#!/usr/bin/env bash\n"
        'cat <<"END"\n'
        "blood test pkg/core/h1.blood --engine vm\n"
        "END\n"
        "cat <<\\END2\n"
        "BLOOD_DB=/tmp/blood-db-h2 blood build --lto full\n"
        "END2\n"
        "cat <<-'END3'\n"
        "\tblood test pkg/core/h3.blood\n"
        "\tEND3\n"
    )
    check_case(
        "m2-make-define-target-vars-heredocs",
        f_m2,
        lambda fs: _assert(
            sorted((f.relpath, f.line, f.rule) for f in fs)
            == [
                ("Makefile", 9, RULE_NO_FULL_LTO),
                ("Makefile", 10, RULE_NO_FULL_LTO),
                ("Makefile", 12, RULE_NO_FULL_LTO),
            ],
            f"unexpected findings: {fs}",
        ),
    )

    # 10. M3: YAML block-scalar indentation (indented VM command caught; commented VM ignored).
    f_m3 = _clean_fixture_files()
    f_m3[".github/workflows/ci.yml"] = (
        "name: CI\n"
        "jobs:\n"
        "  check:\n"
        "    steps:\n"
        "      - run: |\n"
        "          # blood test --engine vm pkg/core\n"
        "          if true; then\n"
        "            blood test --engine vm pkg/core\n"
        "          fi\n"
        "      - run: >-\n"
        "          # blood test --engine vm pkg/core\n"
        "            blood test --engine=vm pkg/core\n"
        "      - run: |2\n"
        "            blood test --engine vm pkg/core\n"
        "      - run: |\n"
        "          blood test pkg/core\n"
        "        env:\n"
        "          BLOOD_TEST_VM: 1\n"
        "      - env:\n"
        "          FOO: bar\n"
        "        run: blood test --engine vm pkg/core\n"
    )
    check_case(
        "m3-yaml-block-scalars",
        f_m3,
        lambda fs: _assert(
            sorted((f.relpath, f.line, f.rule) for f in fs)
            == [
                (".github/workflows/ci.yml", 8, RULE_NO_VM_ENGINE),
                (".github/workflows/ci.yml", 12, RULE_NO_VM_ENGINE),
                (".github/workflows/ci.yml", 14, RULE_NO_VM_ENGINE),
                (".github/workflows/ci.yml", 18, RULE_NO_VM_ENGINE),
                (".github/workflows/ci.yml", 21, RULE_NO_VM_ENGINE),
            ],
            f"unexpected findings: {fs}",
        ),
    )

    # 11. Rule 6 & N1: strict blood-lint.json validation (non-empty, non-list, invalid,
    #     non-dict, duplicate keys, NaN / Infinity / -Infinity).
    for label, payload in (
        ("non-empty-allow", '{"allow": ["unused"]}'),
        ("non-list-allow", '{"allow": "bad"}'),
        ("invalid-json", "{bad json"),
        ("non-dict-root", "[]"),
        ("duplicate-keys", '{"allow": [], "allow": []}'),
        ("nan-constant", '{"allow": [], "x": NaN}'),
        ("inf-constant", '{"allow": [], "x": Infinity}'),
        ("neginf-constant", '{"allow": [], "x": -Infinity}'),
    ):
        fx = _clean_fixture_files()
        fx["blood-lint.json"] = payload
        check_case(
            f"lint-{label}",
            fx,
            lambda fs: _assert(
                len(fs) == 1 and fs[0].rule == RULE_NO_LINT_ALLOWLIST,
                f"unexpected findings: {fs}",
            ),
        )

    # 12. Rule 7 & M4: agents-docs-sync whole-token matching (`make faster` must NOT pass).
    f7 = _clean_fixture_files()
    f7["AGENTS.md"] = (
        "# Near-miss tokens only\n"
        "- make faster\n"
        "- make smoketest\n"
        "- make checker\n"
        "- make pre-pusher\n"
        "- make hygienex\n"
        "- old/scripts/check-dev-hygiene.py2\n"
    )
    check_case(
        "agents-docs-sync-whole-token",
        f7,
        lambda fs: _assert(
            len(fs) == 6 and all(f.rule == RULE_AGENTS_DOCS_SYNC for f in fs),
            f"unexpected findings: {fs}",
        ),
    )

    # 13. Clean fixture with no blood-lint.json.
    f8 = _clean_fixture_files()
    del f8["blood-lint.json"]
    check_case(
        "missing-blood-lint-allowed",
        f8,
        lambda fs: _assert(len(fs) == 0, f"expected 0 findings, got {len(fs)}"),
    )

    # 14. Build-dist / install / pre-push with --opt 3 --lto full must stay clean.
    f9 = _clean_fixture_files()
    f9["Makefile"] = (
        "BLOOD ?= $(HOME)/.blood/bin/blood\n"
        "build-dist:\n"
        '\t"$(BLOOD)" build --release --opt 3 --lto full cradle.main\n'
        "build-gui-dist:\n"
        '\t"$(BLOOD)" build --release --opt 3 --lto full cradle_gui.main\n'
        "build-all-dist:\n"
        '\t"$(BLOOD)" build --release --opt 3 --lto full cradle.main\n'
        "pre-push:\n"
        '\t"$(BLOOD)" build --release --opt 3 --lto full cradle.main\n'
        "install:\n"
        '\t"$(BLOOD)" build --release --opt 3 --lto full cradle.main\n'
    )
    check_case(
        "dist-targets-allowed",
        f9,
        lambda fs: _assert(len(fs) == 0, f"expected 0 findings, got {len(fs)}"),
    )

    # 15. Shell `if blood test ...`, transitive mktemp alias, escaped quote char literal,
    #     and `needs { RenameNoClobberSys }` row.
    f10 = _clean_fixture_files()
    f10["scripts/if_bad.sh"] = (
        "if blood test pkg/core/a.blood; then echo ok; fi\n"
        'STAGE="$(mktemp -d)"\n'
        'DIR="$STAGE"\n'
        'export BLOOD_DB="$DIR/db"\n'
    )
    f10["pkg/core/adv.blood"] = (
        'test "escaped quote char literal" {\n'
        "    let c = '\\''\n"
        "    let d = 'x'\n"
        "    let _ = fork { 1 }\n"
        "}\n"
        "\n"
        'test "needs row service" needs { RenameNoClobberSys } {\n'
        "    assert true\n"
        "}\n"
    )
    check_case(
        "shell-if-mktemp-alias-char-needs",
        f10,
        lambda fs: _assert(
            sorted((f.relpath, f.line, f.rule) for f in fs)
            == [
                ("pkg/core/adv.blood", 1, RULE_TAG_UNCACHEABLE),
                ("pkg/core/adv.blood", 7, RULE_TAG_UNCACHEABLE),
                ("scripts/if_bad.sh", 1, RULE_NO_FILE_TEST),
                ("scripts/if_bad.sh", 4, RULE_NO_EPHEMERAL_DB),
            ],
            f"unexpected findings: {fs}",
        ),
    )

    # 16. Astra sign-off regressions: inline-attributed helper transitive fork,
    #     order-independent chained shell wrappers + workflow LTO/DB checks,
    #     Make $(call BAD,full) numeric $(1) expansion, and YAML >- folded comment.
    f11 = _clean_fixture_files()
    f11["pkg/core/attr_helper.blood"] = (
        "@inline priv fn spawn_helper() {\n"
        "    let _ = fork { 1 }\n"
        "}\n"
        '@test_note("x") @inline fn call_spawn() {\n'
        "    spawn_helper()\n"
        "}\n"
        'test "calls attributed helper" {\n'
        "    call_spawn()\n"
        "}\n"
    )
    f11["scripts/chained_wrap.sh"] = (
        "outer_wrap() {\n"
        '    inner_wrap "$@"\n'
        "}\n"
        "inner_wrap() {\n"
        '    "$@"\n'
        "}\n"
        "outer_blood() {\n"
        '    inner_blood test "$@"\n'
        "}\n"
        "inner_blood() {\n"
        '    "$BLOOD" "$@"\n'
        "}\n"
        'outer_wrap "$BLOOD" test --engine vm pkg/core\n'
        "outer_blood pkg/core/a.blood\n"
    )
    f11[".github/workflows/ci.yml"] = (
        "jobs:\n"
        "  ci:\n"
        "    env: { BLOOD_DB: /tmp/blood-db-ci, BLOOD_LTO: full }\n"
        "    steps:\n"
        "      - name: folded comment should not trigger\n"
        "        run: >-\n"
        "          # disabled\n"
        "          blood test --engine vm\n"
        "      - name: workflow LTO and ephemeral DB caught\n"
        "        run: |\n"
        '          BLOOD_DB="/tmp/blood-db-ci" blood build --release --lto full cradle.main\n'
    )
    f11["Makefile"] = (
        "BLOOD ?= $(HOME)/.blood/bin/blood\n"
        "define BAD\n"
        '\t"$(BLOOD)" build --release --lto $(1) cradle.main\n'
        "endef\n"
        "fast:\n"
        "\t$(call BAD,full)\n"
    )
    check_case(
        "astra-signoff-four-regressions",
        f11,
        lambda fs: _assert(
            sorted((f.relpath, f.line, f.rule) for f in fs)
            == [
                (".github/workflows/ci.yml", 3, RULE_NO_EPHEMERAL_DB),
                (".github/workflows/ci.yml", 3, RULE_NO_FULL_LTO),
                (".github/workflows/ci.yml", 11, RULE_NO_EPHEMERAL_DB),
                (".github/workflows/ci.yml", 11, RULE_NO_FULL_LTO),
                ("Makefile", 6, RULE_NO_FULL_LTO),
                ("pkg/core/attr_helper.blood", 7, RULE_TAG_UNCACHEABLE),
                ("scripts/chained_wrap.sh", 13, RULE_NO_VM_ENGINE),
                ("scripts/chained_wrap.sh", 14, RULE_NO_FILE_TEST),
            ],
            f"unexpected findings: {fs}",
        ),
    )

    # 16b. File-size ratchet: new file > 750L fails, owed file growing past ceiling fails,
    #      owed file at/below ceiling passes.
    f_fs = _clean_fixture_files()
    f_fs["scripts/file-size-owed.json"] = '{"pkg/core/big_ok.blood": 760, "pkg/core/big_grew.blood": 760}\n'
    f_fs["pkg/core/big_ok.blood"] = "// line\n" * 760
    f_fs["pkg/core/big_grew.blood"] = "// line\n" * 761
    f_fs["pkg/core/new_big.blood"] = "// line\n" * 751
    check_case(
        "file-size-ratchet",
        f_fs,
        lambda fs: _assert(
            sorted((f.relpath, f.rule) for f in fs)
            == [
                ("pkg/core/big_grew.blood", RULE_FILE_SIZE_RATCHET),
                ("pkg/core/new_big.blood", RULE_FILE_SIZE_RATCHET),
            ],
            f"unexpected findings: {fs}",
        ),
    )

    elapsed_ms = (time.perf_counter() - start) * 1000.0
    print(f"ok: dev-hygiene self-test passed ({cases} cases, {elapsed_ms:.1f} ms)")
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    root_path = Path(os.path.realpath(__file__)).parent.parent
    self_test = False
    i = 0
    while i < len(raw_args):
        arg = raw_args[i]
        if arg in ("-h", "--help"):
            print("usage: check-dev-hygiene.py [--root DIR] [--self-test]")
            return 0
        if arg == "--self-test":
            self_test = True
            i += 1
            continue
        if arg == "--root":
            if i + 1 >= len(raw_args):
                print("error: --root requires a directory argument", file=sys.stderr)
                return 2
            root_path = Path(raw_args[i + 1])
            i += 2
            continue
        if arg.startswith("--root="):
            root_path = Path(arg[len("--root=") :])
            i += 1
            continue
        print(f"error: unknown argument: {arg}", file=sys.stderr)
        return 2

    if self_test:
        try:
            return run_self_test()
        except AssertionError as exc:
            print(f"FAIL: {exc}", file=sys.stderr)
            return 1

    root = root_path.resolve()
    if not root.is_dir():
        print(f"error: --root directory does not exist: {root_path}", file=sys.stderr)
        return 2

    start = time.perf_counter()
    findings = run_checks(root)
    elapsed_ms = (time.perf_counter() - start) * 1000.0

    if findings:
        for finding in findings:
            print(finding.format(), file=sys.stderr)
        print(f"FAIL: {len(findings)} hygiene finding(s)", file=sys.stderr)
        return 1

    print(f"ok: dev-hygiene passed (0 findings, {elapsed_ms:.1f} ms)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
