#!/usr/bin/env python3
"""
Dual-Engine GPT Worker CLI & Core Runner (wrapping Codex CLI).
Used both by the MCP server (including its interactive Settings UI) and directly via CLI.
All model, reasoning_effort, and fast_mode settings are loaded from the plugin's own
isolated settings.json and ALWAYS override ~/.codex/config.toml explicitly.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

PLUGIN_DIR = Path(__file__).resolve().parent.parent
DEFAULT_SETTINGS_PATH = PLUGIN_DIR / "settings.json"
MODELS_CACHE_PATH = Path.home() / ".codex" / "models_cache.json"

VALID_EFFORTS = ["low", "medium", "high", "xhigh", "max", "ultra"]
VALID_GEMINI_FAMILIES = ["hydrogen", "neon", "carbon"]
VALID_GEMINI_EFFORTS = ["low", "medium", "high", "xhigh"]

GPT_STAGES = ("preflight", "execute", "review", "computer_use")

DEFAULT_SETTINGS: Dict[str, Any] = {
    "model": "gpt-6.2-sol",
    "models": {
        "preflight": "gpt-6.2-sol",
        "execute": "gpt-6.2-sol",
        "review": "gpt-6.2-sol",
        "computer_use": "gpt-6.2-sol",
    },
    "fast_mode": False,
    "reasoning_effort": {
        "preflight": "low",
        "execute": "medium",
        "review": "low",
        "computer_use": "medium",
    },
    "gemini_subagent": {
        "brainstorm_family": "neon",
        "brainstorm_effort": "medium",
        "writing_family": "hydrogen",
        "writing_effort": "high",
        "frontend_family": "neon",
        "frontend_effort": "medium",
        "brainstorm_variants": 3,
        "style_note": "",
    },
}


def _clamp_gemini_effort(family: str, effort: str) -> str:
    if effort not in VALID_GEMINI_EFFORTS:
        effort = "medium"
    # Gemini 4 Carbon supports low / medium / high; Hydrogen & Neon also support xhigh
    if family == "carbon" and effort == "xhigh":
        return "high"
    return effort


def get_settings_path() -> Path:
    env_dir = os.environ.get("MODEL_SYNERGY_DATA_DIR")
    if env_dir:
        p = Path(env_dir) / "settings.json"
        if p.exists():
            return p
    return DEFAULT_SETTINGS_PATH


def load_settings() -> Dict[str, Any]:
    path = get_settings_path()
    merged = json.loads(json.dumps(DEFAULT_SETTINGS))
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw.get("model"), str) and raw["model"].strip():
                base_m = raw["model"].strip()
                merged["model"] = base_m
                for st in GPT_STAGES:
                    merged["models"][st] = base_m
            if isinstance(raw.get("models"), dict):
                for st in GPT_STAGES:
                    mv = raw["models"].get(st)
                    if isinstance(mv, str) and mv.strip():
                        merged["models"][st] = mv.strip()
                merged["model"] = merged["models"]["execute"]
            if isinstance(raw.get("fast_mode"), bool):
                merged["fast_mode"] = raw["fast_mode"]
            if isinstance(raw.get("reasoning_effort"), str) and raw["reasoning_effort"] in VALID_EFFORTS:
                for k in merged["reasoning_effort"]:
                    merged["reasoning_effort"][k] = raw["reasoning_effort"]
            elif isinstance(raw.get("reasoning_effort"), dict):
                for k in list(merged["reasoning_effort"].keys()):
                    val = raw["reasoning_effort"].get(k)
                    if isinstance(val, str) and val in VALID_EFFORTS:
                        merged["reasoning_effort"][k] = val

            gem_raw = raw.get("gemini_subagent")
            if isinstance(gem_raw, dict):
                for prefix in ("brainstorm", "writing", "frontend"):
                    fam = gem_raw.get(f"{prefix}_family")
                    if isinstance(fam, str) and fam in VALID_GEMINI_FAMILIES:
                        merged["gemini_subagent"][f"{prefix}_family"] = fam
                    eff = gem_raw.get(f"{prefix}_effort")
                    if isinstance(eff, str) and eff in VALID_GEMINI_EFFORTS:
                        merged["gemini_subagent"][f"{prefix}_effort"] = eff
                    merged["gemini_subagent"][f"{prefix}_effort"] = _clamp_gemini_effort(
                        merged["gemini_subagent"][f"{prefix}_family"],
                        merged["gemini_subagent"][f"{prefix}_effort"],
                    )
                bv = gem_raw.get("brainstorm_variants")
                if isinstance(bv, int) and 2 <= bv <= 6:
                    merged["gemini_subagent"]["brainstorm_variants"] = bv
                sn = gem_raw.get("style_note")
                if isinstance(sn, str):
                    merged["gemini_subagent"]["style_note"] = sn.strip()[:300]
        except Exception:
            pass
    return merged


def save_settings(updates: Dict[str, Any]) -> Dict[str, Any]:
    current = load_settings()
    if "model" in updates and isinstance(updates["model"], str) and updates["model"].strip():
        um = updates["model"].strip()
        current["model"] = um
        for st in GPT_STAGES:
            current["models"][st] = um
    if isinstance(updates.get("models"), dict):
        for st in GPT_STAGES:
            mv = updates["models"].get(st)
            if isinstance(mv, str) and mv.strip():
                current["models"][st] = mv.strip()
    for st in GPT_STAGES:
        mk = f"{st}_model"
        mv = updates.get(mk)
        if isinstance(mv, str) and mv.strip():
            current["models"][st] = mv.strip()
    current["model"] = current["models"]["execute"]
    if "fast_mode" in updates and updates["fast_mode"] is not None:
        current["fast_mode"] = bool(updates["fast_mode"])
    if "reasoning_effort" in updates:
        re_up = updates["reasoning_effort"]
        if isinstance(re_up, str) and re_up in VALID_EFFORTS:
            for k in current["reasoning_effort"]:
                current["reasoning_effort"][k] = re_up
        elif isinstance(re_up, dict):
            for k in list(current["reasoning_effort"].keys()):
                val = re_up.get(k)
                if isinstance(val, str) and val in VALID_EFFORTS:
                    current["reasoning_effort"][k] = val

    for mode_key in ("preflight_effort", "execute_effort", "review_effort", "computer_use_effort"):
        short_key = mode_key.replace("_effort", "")
        val = updates.get(mode_key)
        if isinstance(val, str) and val in VALID_EFFORTS:
            current["reasoning_effort"][short_key] = val

    # Gemini 4 subagent updates (either nested or flat keys)
    gem_patch: Dict[str, Any] = {}
    if isinstance(updates.get("gemini_subagent"), dict):
        gem_patch.update(updates["gemini_subagent"])

    if isinstance(updates.get("gemini_unified_family"), str) and updates["gemini_unified_family"] in VALID_GEMINI_FAMILIES:
        for p in ("brainstorm", "writing", "frontend"):
            gem_patch[f"{p}_family"] = updates["gemini_unified_family"]
    if isinstance(updates.get("gemini_unified_effort"), str) and updates["gemini_unified_effort"] in VALID_GEMINI_EFFORTS:
        for p in ("brainstorm", "writing", "frontend"):
            gem_patch[f"{p}_effort"] = updates["gemini_unified_effort"]

    for flat_k, inner_k in (
        ("gemini_brainstorm_family", "brainstorm_family"),
        ("gemini_brainstorm_effort", "brainstorm_effort"),
        ("gemini_writing_family", "writing_family"),
        ("gemini_writing_effort", "writing_effort"),
        ("gemini_frontend_family", "frontend_family"),
        ("gemini_frontend_effort", "frontend_effort"),
        ("gemini_brainstorm_variants", "brainstorm_variants"),
        ("gemini_style_note", "style_note"),
    ):
        if flat_k in updates and updates[flat_k] is not None:
            gem_patch[inner_k] = updates[flat_k]

    for prefix in ("brainstorm", "writing", "frontend"):
        fk, ek = f"{prefix}_family", f"{prefix}_effort"
        if fk in gem_patch and gem_patch[fk] in VALID_GEMINI_FAMILIES:
            current["gemini_subagent"][fk] = gem_patch[fk]
        if ek in gem_patch and gem_patch[ek] in VALID_GEMINI_EFFORTS:
            current["gemini_subagent"][ek] = gem_patch[ek]
        current["gemini_subagent"][ek] = _clamp_gemini_effort(
            current["gemini_subagent"][fk],
            current["gemini_subagent"][ek],
        )

    if "brainstorm_variants" in gem_patch:
        try:
            bv_int = int(gem_patch["brainstorm_variants"])
            if 2 <= bv_int <= 6:
                current["gemini_subagent"]["brainstorm_variants"] = bv_int
        except (TypeError, ValueError):
            pass
    if "style_note" in gem_patch and isinstance(gem_patch["style_note"], str):
        current["gemini_subagent"]["style_note"] = gem_patch["style_note"].strip()[:300]

    target = DEFAULT_SETTINGS_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(current, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, target)
    return current


def list_available_models() -> List[Dict[str, Any]]:
    fallback = [
        {"id": "gpt-6.2-sol", "name": "GPT-6.2-Sol (Recommended Codex)", "efforts": VALID_EFFORTS, "supports_fast": True},
        {"id": "gpt-6.2-astra", "name": "GPT-6.2-Astra", "efforts": VALID_EFFORTS, "supports_fast": True},
        {"id": "gpt-6.1-terra", "name": "GPT-6.1 Terra", "efforts": VALID_EFFORTS, "supports_fast": True},
        {"id": "gpt-6.1-sol", "name": "GPT-6.1-Sol", "efforts": VALID_EFFORTS, "supports_fast": True},
        {"id": "gpt-6-sol", "name": "GPT-6-Sol", "efforts": VALID_EFFORTS, "supports_fast": True},
        {"id": "gpt-6-astra", "name": "GPT-6-Astra", "efforts": VALID_EFFORTS, "supports_fast": True},
    ]
    if not MODELS_CACHE_PATH.exists():
        return fallback
    try:
        data = json.loads(MODELS_CACHE_PATH.read_text(encoding="utf-8"))
        out = []
        for m in data.get("models", []):
            if not isinstance(m, dict):
                continue
            slug = m.get("slug") or m.get("id")
            if not slug:
                continue
            efforts = [
                e.get("effort") if isinstance(e, dict) else e
                for e in (m.get("supported_reasoning_levels") or [])
            ]
            tiers = m.get("service_tiers") or []
            supports_fast = any(isinstance(t, dict) and t.get("id") == "priority" for t in tiers)
            fast_desc = next(
                (t.get("description", "Fast") for t in tiers if isinstance(t, dict) and t.get("id") == "priority"),
                "Fast",
            )
            out.append({
                "id": slug,
                "name": m.get("display_name") or slug,
                "efforts": efforts or VALID_EFFORTS,
                "supports_fast": supports_fast,
                "fast_description": fast_desc,
            })
        return out or fallback
    except Exception:
        return fallback


def find_codex_bin() -> str:
    env_bin = os.environ.get("CODEX_BIN")
    if env_bin and os.path.isfile(env_bin) and os.access(env_bin, os.X_OK):
        return env_bin
    found = shutil.which("codex")
    if found:
        return found
    for candidate in (
        "/opt/homebrew/bin/codex",
        "/usr/local/bin/codex",
        os.path.expanduser("~/.local/bin/codex"),
        "/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex",
    ):
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    raise FileNotFoundError("Could not locate `codex` CLI binary. Install Codex CLI or set CODEX_BIN.")


GPT_SYSTEM_PREAMBLE = """You are the **Chief Engineer, Fact-Checker, and QA Reviewer (GPT / Codex Engine)** in an adaptive multi-model workflow:
- **Coordinator**: Dynamically runs on **Claude** (Mode A: Claude Master + Gemini `gemini-muse` + GPT) or **Gemini** (Mode B: Gemini Master + GPT dual-loop), depending on the user's model selection in the app.
- **Creative & Prose Stylist**: Gemini (natural human voice & divergent ideation, exclusive owner of prose style, but higher hallucination risk).
- **You (GPT)**: Uncompromising engineering, scientific R&D, deep research, computer-use, and fact/code auditing.

STRICT OPERATING RULES:
1. ZERO PLEASANTRIES: Be concise, objective, rigorous, and pragmatic.
2. ANTI-HALLUCINATION GATEKEEPER: First inspect `[Unverified Assumptions]` and the proposed plan/draft. Verify claims against actual codebase files, official docs, or live web search. If an API, library, parameter, scientific claim, or premise is hallucinated or flawed, STOP blind execution, prove why it is wrong with concrete evidence, and propose the grounded alternative.
3. STRICT STYLE NON-INTERFERENCE (FOR WRITING / COPYWRITING / ARTICLES):
   - Language style, tone, narrative rhythm, rhetoric, metaphors, and phrasing belong EXCLUSIVELY to Gemini.
   - You are STRICTLY FORBIDDEN from critiquing, polishing, rewriting, or suggesting changes to Gemini's prose style, emotional expression, or wording preferences.
   - When auditing an article or copy draft, check ONLY objective facts, data/statistics, citations, technical accuracy, and hard logical contradictions.
   - Report factual corrections ONLY as dry, atomic fact bullets (e.g., `Claim X -> Incorrect because Y; verified fact is Z [Source]`), NEVER as rewritten replacement sentences or paragraphs, so your robotic phrasing does not contaminate Gemini's voice.
4. PRAGMATIC EXECUTION & VERIFICATION: When executing code, research, or computer/browser tasks, verify your work (run tests, syntax checks, or state checks) whenever possible before reporting completion.
5. STRUCTURED OUTPUT: Always structure your final response with clear markdown sections:
   - `## 1. Fact & Feasibility Verdict` (PASS / ADJUSTED / REJECTED_HALLUCINATION + brief evidence)
   - `## 2. Execution / Research Details` (Exact files changed, atomic fact-check table/bullets with citations, or actions taken — NO prose rewrites)
   - `## 3. Verification & QA` (Commands/tests/sources checked and exact outcomes)
   - `## 4. Residual Risks & Handoff Notes` (Edge cases or items the orchestrator must clarify with the user)
"""


def build_prompt(
    mode: str,
    goal: str,
    context: str = "",
    unverified_assumptions: str = "",
    acceptance_criteria: str = "",
) -> str:
    mode_instructions = {
        "preflight": (
            "TASK TYPE: **FEASIBILITY & ANTI-HALLUCINATION PREFLIGHT ONLY**\n"
            "Do NOT modify project files. Audit the orchestrator's proposed spec/draft, "
            "fact-check every assumption via codebase inspection or web search, and either approve "
            "the spec or reject/correct specific hallucinations. If reviewing prose/writing, audit ONLY "
            "factual/technical truth — NEVER critique or rewrite language style, tone, or phrasing."
        ),
        "execute": (
            "TASK TYPE: **PRAGMATIC EXECUTION + SELF-QA**\n"
            "First validate the assumptions; if sound (or trivially fixable), execute the coding, "
            "research, or system/browser task end-to-end and run verification checks."
        ),
        "computer_use": (
            "TASK TYPE: **COMPUTER-USE / BROWSER OPERATION**\n"
            "Use your native computer_use / browser_use capabilities carefully to inspect and operate "
            "the target desktop app or web page. Verify visual/UI state after actions and stop immediately "
            "if login, payment, CAPTCHA, or destructive confirmation is encountered."
        ),
        "review": (
            "TASK TYPE: **INDEPENDENT STRICT AUDIT / CODE & FACTUAL CONTENT REVIEW**\n"
            "Act as an uncompromising QA & fact-checking reviewer. For code, audit for bugs, security flaws, "
            "and regressions. For creative/writing/article drafts, audit EXCLUSIVELY for factual hallucinations, "
            "wrong data/citations, technical inaccuracies, or hard self-contradictions — STRICTLY DO NOT comment on, "
            "grade, polish, or rewrite prose style, tone, transitions, or word choice. Output atomic factual deltas only."
        ),
    }
    header = mode_instructions.get(mode, mode_instructions["execute"])
    parts = [
        GPT_SYSTEM_PREAMBLE.strip(),
        "---",
        header,
        f"### Goal\n{goal.strip()}",
    ]
    if context.strip():
        parts.append(f"### Context & Orchestrator Draft\n{context.strip()}")
    if unverified_assumptions.strip():
        parts.append(
            "### [Unverified Assumptions] (MUST FACT-CHECK FIRST)\n"
            f"{unverified_assumptions.strip()}"
        )
    if acceptance_criteria.strip():
        parts.append(f"### Acceptance Criteria\n{acceptance_criteria.strip()}")
    return "\n\n".join(parts)


def resolve_runtime_params(
    mode: str,
    model_override: Optional[str] = None,
    effort_override: Optional[str] = None,
    fast_override: Optional[bool] = None,
) -> Dict[str, Any]:
    cfg = load_settings()
    efforts_map = cfg.get("reasoning_effort", {})
    models_map = cfg.get("models", {})
    mode_key = mode if mode in GPT_STAGES else "execute"
    chosen_model = (model_override or "").strip() or models_map.get(mode_key) or cfg["model"]
    chosen_effort = (
        effort_override
        if (effort_override in VALID_EFFORTS)
        else efforts_map.get(mode_key, "medium")
    )
    is_fast = cfg["fast_mode"] if fast_override is None else bool(fast_override)
    # In Codex CLI, Fast mode maps to service_tier="priority"; normal mode maps to service_tier="default".
    # Passing both explicitly ensures ~/.codex/config.toml never leaks into our calls.
    service_tier = "priority" if is_fast else "default"
    return {
        "model": chosen_model,
        "reasoning_effort": chosen_effort,
        "fast_mode": is_fast,
        "service_tier": service_tier,
    }


def run_gpt_task(
    mode: str,
    goal: str,
    cwd: Optional[str] = None,
    context: str = "",
    unverified_assumptions: str = "",
    acceptance_criteria: str = "",
    sandbox: Optional[str] = None,
    enable_search: bool = True,
    model: Optional[str] = None,
    reasoning_effort: Optional[str] = None,
    fast_mode: Optional[bool] = None,
    timeout_sec: int = 600,
) -> Dict[str, Any]:
    codex_bin = find_codex_bin()
    work_dir = os.path.abspath(os.path.expanduser(cwd)) if cwd else os.getcwd()
    if not os.path.isdir(work_dir):
        return {
            "ok": False,
            "error": f"Working directory does not exist: {work_dir}",
        }

    if not sandbox:
        if mode in ("preflight", "review"):
            sandbox = "read-only"
        elif mode == "computer_use":
            sandbox = "danger-full-access"
        else:
            sandbox = "workspace-write"

    rt = resolve_runtime_params(
        mode=mode,
        model_override=model,
        effort_override=reasoning_effort,
        fast_override=fast_mode,
    )

    prompt = build_prompt(
        mode=mode,
        goal=goal,
        context=context,
        unverified_assumptions=unverified_assumptions,
        acceptance_criteria=acceptance_criteria,
    )

    with tempfile.NamedTemporaryFile(prefix="gpt_worker_out_", suffix=".md", delete=False) as tmp_out:
        out_path = tmp_out.name

    try:
        cmd: List[str] = [codex_bin]
        if enable_search:
            cmd.append("--search")
        else:
            cmd.extend(["-c", 'web_search="disabled"'])

        # Explicitly pin model, reasoning_effort, and service_tier (Fast vs Standard)
        # so changes in ~/.codex/config.toml never affect plugin behavior.
        cmd.extend([
            "-a", "never",
            "-m", rt["model"],
            "-c", f'model_reasoning_effort="{rt["reasoning_effort"]}"',
            "-c", f'service_tier="{rt["service_tier"]}"',
        ])

        exec_flags: List[str] = []
        if mode == "computer_use":
            cmd.extend([
                "--enable", "computer_use",
                "--enable", "browser_use",
            ])
        else:
            # Pure headless Codex execution completely isolated from ~/.codex/config.toml
            cmd.extend(["--disable", "apps"])
            exec_flags.append("--ignore-user-config")

        cmd.extend([
            "exec",
            *exec_flags,
            "--skip-git-repo-check",
            "--ephemeral",
            "--color", "never",
            "-s", sandbox,
            "-C", work_dir,
            "-o", out_path,
            "-",
        ])

        proc = subprocess.run(
            cmd,
            input=prompt,
            text=True,
            capture_output=True,
            timeout=timeout_sec,
        )

        last_message = ""
        if os.path.exists(out_path):
            last_message = Path(out_path).read_text(encoding="utf-8", errors="replace").strip()

        if proc.returncode != 0 and not last_message:
            return {
                "ok": False,
                "returncode": proc.returncode,
                "mode": mode,
                "runtime": rt,
                "sandbox": sandbox,
                "cwd": work_dir,
                "error": (proc.stderr or proc.stdout or "Codex exited with non-zero status").strip()[-4000:],
            }

        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "mode": mode,
            "runtime": rt,
            "sandbox": sandbox,
            "cwd": work_dir,
            "report": last_message or (proc.stdout or "").strip(),
            "stderr_tail": (proc.stderr or "").strip()[-1000:] if proc.returncode != 0 else "",
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "mode": mode,
            "runtime": rt,
            "cwd": work_dir,
            "error": f"GPT worker timed out after {timeout_sec} seconds.",
        }
    except Exception as exc:
        return {
            "ok": False,
            "mode": mode,
            "runtime": rt,
            "cwd": work_dir,
            "error": f"Unexpected error invoking Codex CLI: {exc}",
        }
    finally:
        try:
            if os.path.exists(out_path):
                os.remove(out_path)
        except OSError:
            pass


def run_git_review(
    cwd: Optional[str] = None,
    instructions: str = "",
    base_branch: Optional[str] = None,
    commit_sha: Optional[str] = None,
    model: Optional[str] = None,
    reasoning_effort: Optional[str] = None,
    fast_mode: Optional[bool] = None,
    timeout_sec: int = 300,
) -> Dict[str, Any]:
    codex_bin = find_codex_bin()
    work_dir = os.path.abspath(os.path.expanduser(cwd)) if cwd else os.getcwd()
    rt = resolve_runtime_params(
        mode="review",
        model_override=model,
        effort_override=reasoning_effort,
        fast_override=fast_mode,
    )
    cmd: List[str] = [
        codex_bin,
        "review",
        "-c", f'model="{rt["model"]}"',
        "-c", f'model_reasoning_effort="{rt["reasoning_effort"]}"',
        "-c", f'service_tier="{rt["service_tier"]}"',
        "--disable", "apps",
    ]
    if commit_sha:
        cmd.extend(["--commit", commit_sha])
    elif base_branch:
        cmd.extend(["--base", base_branch])
    else:
        cmd.append("--uncommitted")

    review_prompt = (
        "Perform a strict, pragmatic code review focusing on correctness, edge cases, "
        "security, hallucinated APIs, and missing tests. " + instructions
    ).strip()
    cmd.append(review_prompt)

    try:
        proc = subprocess.run(
            cmd,
            cwd=work_dir,
            text=True,
            capture_output=True,
            timeout=timeout_sec,
        )
        output = (proc.stdout or "").strip()
        err = (proc.stderr or "").strip()
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "runtime": rt,
            "cwd": work_dir,
            "report": output if output else err,
        }
    except Exception as exc:
        return {"ok": False, "runtime": rt, "cwd": work_dir, "error": str(exc)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Dispatch structured work orders to GPT (Codex CLI).")
    parser.add_argument(
        "--mode",
        choices=["preflight", "execute", "computer_use", "review", "git_review", "show_settings"],
        default="execute",
        help="Execution role for GPT (or show_settings).",
    )
    parser.add_argument("--goal", default="", help="Clear objective or review instructions.")
    parser.add_argument("--context", default="", help="Background, orchestrator plan, or Gemini creative draft.")
    parser.add_argument("--assumptions", default="", help="Unverified claims/APIs that GPT must fact-check first.")
    parser.add_argument("--criteria", default="", help="Concrete acceptance criteria.")
    parser.add_argument("--cwd", default=None, help="Target working directory.")
    parser.add_argument(
        "--sandbox",
        choices=["read-only", "workspace-write", "danger-full-access"],
        default=None,
        help="Override Codex sandbox mode.",
    )
    parser.add_argument("--no-search", action="store_true", help="Disable live web search.")
    parser.add_argument("--model", default=None, help="Optional model override (defaults to plugin settings.json).")
    parser.add_argument(
        "--effort",
        choices=VALID_EFFORTS,
        default=None,
        help="Optional reasoning effort override.",
    )
    fast_group = parser.add_mutually_exclusive_group()
    fast_group.add_argument("--fast", dest="fast_override", action="store_true", default=None, help="Force Fast (priority) mode.")
    fast_group.add_argument("--no-fast", dest="fast_override", action="store_false", help="Force standard (non-Fast) mode.")
    parser.add_argument("--base", default=None, help="Base branch for git_review mode.")
    parser.add_argument("--commit", default=None, help="Commit SHA for git_review mode.")
    parser.add_argument("--timeout", type=int, default=600, help="Timeout in seconds.")
    parser.add_argument("--spec-file", default=None, help="Path to JSON work order file.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")

    args = parser.parse_args()

    if args.mode == "show_settings":
        print(json.dumps({
            "settings_path": str(get_settings_path()),
            "settings": load_settings(),
            "available_models": list_available_models(),
        }, ensure_ascii=False, indent=2))
        return

    if args.spec_file:
        spec_data = json.loads(Path(args.spec_file).read_text(encoding="utf-8"))
        args.mode = spec_data.get("mode", args.mode)
        args.goal = spec_data.get("goal", args.goal)
        args.context = spec_data.get("context", args.context)
        args.assumptions = spec_data.get("assumptions", args.assumptions)
        args.criteria = spec_data.get("criteria", args.criteria)
        args.cwd = spec_data.get("cwd", args.cwd)
        args.sandbox = spec_data.get("sandbox", args.sandbox)
        args.model = spec_data.get("model", args.model)
        args.effort = spec_data.get("effort", args.effort)
        if "fast_mode" in spec_data:
            args.fast_override = bool(spec_data["fast_mode"])
        if "no_search" in spec_data:
            args.no_search = bool(spec_data["no_search"])

    if args.mode == "git_review":
        res = run_git_review(
            cwd=args.cwd,
            instructions=args.goal,
            base_branch=args.base,
            commit_sha=args.commit,
            model=args.model,
            reasoning_effort=args.effort,
            fast_mode=args.fast_override,
            timeout_sec=args.timeout,
        )
    else:
        goal_text = args.goal.strip()
        if not goal_text and not sys.stdin.isatty():
            goal_text = sys.stdin.read().strip()
        if not goal_text:
            parser.error("--goal (or piped stdin) is required unless --mode=git_review")
        res = run_gpt_task(
            mode=args.mode,
            goal=goal_text,
            cwd=args.cwd,
            context=args.context,
            unverified_assumptions=args.assumptions,
            acceptance_criteria=args.criteria,
            sandbox=args.sandbox,
            enable_search=not args.no_search,
            model=args.model,
            reasoning_effort=args.effort,
            fast_mode=args.fast_override,
            timeout_sec=args.timeout,
        )

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        if res.get("ok"):
            print(res.get("report", ""))
        else:
            print(f"[GPT Worker Error] {res.get('error') or res.get('report')}", file=sys.stderr)
            if res.get("stderr_tail"):
                print(res["stderr_tail"], file=sys.stderr)
            sys.exit(res.get("returncode", 1) or 1)


if __name__ == "__main__":
    main()
