#!/usr/bin/env python3
"""
Zero-dependency Stdio MCP Server exposing GPT (Codex CLI) tools + interactive GPT Settings MCP App UI.
Supports both newline-delimited JSON-RPC (MCP 2024-11-05 / 2025-03-26) and Content-Length framing.
"""

import importlib
import json
import os
import sys
import traceback
from pathlib import Path
from typing import Any, Dict, Optional

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGIN_DIR = Path(SCRIPT_DIR).parent
UI_HTML_PATH = PLUGIN_DIR / "ui" / "settings_app.html"
APP_URI = "ui://model-synergy/settings.html"

if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import gpt_worker  # noqa: E402


def _worker():
    return importlib.reload(gpt_worker)


PANE_META = {
    "ui": {"resourceUri": APP_URI},
    "com.google.antigravity/ui": {
        "entrypoints": [
            {"type": "aux_pane", "title": "Synergy Settings"},
            {"type": "global", "title": "Synergy Settings"},
        ]
    },
}

APP_ONLY_META = {
    "ui": {"visibility": ["app"]},
}


TOOLS = [
    {
        "name": "gpt_preflight_factcheck",
        "description": (
            "Anti-hallucination gatekeeper & technical/factual reviewer powered by GPT (Codex read-only). "
            "Call this BEFORE executing non-trivial plans, research claims, or creative/writing drafts from Gemini/Neon to "
            "verify APIs, libraries, scientific/factual claims, and architectural feasibility. "
            "For writing tasks, GPT checks ONLY objective facts and NEVER interferes with prose style."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "goal": {
                    "type": "string",
                    "description": "What needs to be verified or audited for feasibility/accuracy.",
                },
                "proposed_spec_or_draft": {
                    "type": "string",
                    "description": "The proposed architecture, task plan, or Gemini creative draft to fact-check.",
                },
                "unverified_assumptions": {
                    "type": "string",
                    "description": "Explicit list of uncertain APIs, facts, library versions, or edge cases GPT must verify first.",
                },
                "cwd": {
                    "type": "string",
                    "description": "Absolute path to the relevant project/workspace directory (optional).",
                },
                "enable_search": {
                    "type": "boolean",
                    "description": "Set true when external web fact-checking is needed (e.g. verifying real-world facts/citations in articles); false for fast local-only code checks.",
                },
            },
            "required": ["goal", "proposed_spec_or_draft"],
        },
    },
    {
        "name": "gpt_execute_task",
        "description": (
            "Pragmatic Chief Engineer & Researcher powered by GPT (Codex CLI). "
            "Delegate non-trivial coding (>15 lines), debugging, R&D prototyping, deep web/technical research, "
            "or desktop/browser computer-use operations here after structuring a clear work order."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "goal": {
                    "type": "string",
                    "description": "Clear, unambiguous engineering, research, or automation objective.",
                },
                "context": {
                    "type": "string",
                    "description": "Relevant background, file paths, constraints, or approved design spec.",
                },
                "unverified_assumptions": {
                    "type": "string",
                    "description": "Any remaining assumptions GPT must check before writing code or taking actions.",
                },
                "acceptance_criteria": {
                    "type": "string",
                    "description": "Concrete tests, checks, or output requirements GPT must satisfy before returning.",
                },
                "cwd": {
                    "type": "string",
                    "description": "Absolute path to the working directory where GPT should operate.",
                },
                "use_computer": {
                    "type": "boolean",
                    "description": "Set true ONLY when the task requires GPT computer-use / desktop & browser GUI control.",
                },
                "timeout_sec": {
                    "type": "integer",
                    "description": "Max execution time in seconds (default: 165).",
                },
            },
            "required": ["goal"],
        },
    },
    {
        "name": "gpt_strict_review",
        "description": (
            "Uncompromising QA & Code/Factual Auditor powered by GPT. "
            "Use to audit uncommitted git changes, specific commits, code files, or final research/article drafts. "
            "For code: checks bugs, regressions, and security. For writing/articles: checks ONLY factual accuracy, "
            "data, and citations (strictly forbidden from critiquing or rewriting Gemini's prose style)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "review_focus": {
                    "type": "string",
                    "description": "What to review and specific quality/accuracy criteria to check.",
                },
                "content_or_context": {
                    "type": "string",
                    "description": "Draft text, file paths, or context to review (optional if git_diff_only is true).",
                },
                "cwd": {
                    "type": "string",
                    "description": "Absolute path to the repository or working directory.",
                },
                "git_diff_only": {
                    "type": "boolean",
                    "description": "Set true to run native `codex review --uncommitted` on a Git repository.",
                },
                "base_branch": {
                    "type": "string",
                    "description": "Optional base branch when git_diff_only is true.",
                },
                "enable_search": {
                    "type": "boolean",
                    "description": "Set true when auditing real-world facts, data, or citations in writing/articles; false (default) for fast local code review.",
                },
            },
            "required": ["review_focus"],
        },
    },
    {
        "name": "gpt_settings",
        "title": "Synergy Settings",
        "description": (
            "Open the interactive Multi-Model Synergy Subagent Settings panel or read/update isolated settings for: "
            "1) GPT (Codex) subagent (model, per-stage reasoning effort, Fast mode — active under BOTH Claude and Gemini coordinators, unaffected by ~/.codex/config.toml); "
            "2) Gemini (`gemini-muse`) subagent (brainstorm model tier, writing model tier, brainstorm variant count, style note — active ONLY when Claude is the coordinator). "
            "Call with {} to view current settings."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "model": {
                    "type": "string",
                    "description": "Optional unified GPT Codex model ID across all 4 stages (e.g. 'gpt-6.2-sol', 'gpt-6.2-astra').",
                },
                "preflight_model": {
                    "type": "string",
                    "description": "Optional GPT Codex model ID specifically for preflight fact-checking.",
                },
                "execute_model": {
                    "type": "string",
                    "description": "Optional GPT Codex model ID specifically for coding/research execution.",
                },
                "review_model": {
                    "type": "string",
                    "description": "Optional GPT Codex model ID specifically for strict QA/review.",
                },
                "computer_use_model": {
                    "type": "string",
                    "description": "Optional GPT Codex model ID specifically for desktop/browser computer-use.",
                },
                "fast_mode": {
                    "type": "boolean",
                    "description": "Optional GPT Fast mode toggle (priority service tier). Active under both coordinators.",
                },
                "reasoning_effort": {
                    "type": "string",
                    "enum": ["low", "medium", "high", "xhigh", "max", "ultra"],
                    "description": "Optional unified GPT reasoning effort across all stages. Active under both coordinators.",
                },
                "preflight_effort": {
                    "type": "string",
                    "enum": ["low", "medium", "high", "xhigh", "max", "ultra"],
                    "description": "Optional GPT reasoning effort for preflight fact-checking.",
                },
                "execute_effort": {
                    "type": "string",
                    "enum": ["low", "medium", "high", "xhigh", "max", "ultra"],
                    "description": "Optional GPT reasoning effort for coding/research execution.",
                },
                "review_effort": {
                    "type": "string",
                    "enum": ["low", "medium", "high", "xhigh", "max", "ultra"],
                    "description": "Optional GPT reasoning effort for strict QA/review.",
                },
                "computer_use_effort": {
                    "type": "string",
                    "enum": ["low", "medium", "high", "xhigh", "max", "ultra"],
                    "description": "Optional GPT reasoning effort for desktop/browser computer-use.",
                },
                "gemini_brainstorm_family": {
                    "type": "string",
                    "enum": ["hydrogen", "neon", "carbon"],
                    "description": "Claude-coordinator ONLY: Gemini 4 family for creative brainstorming (`hydrogen` | `neon` | `carbon`).",
                },
                "gemini_brainstorm_effort": {
                    "type": "string",
                    "enum": ["low", "medium", "high", "xhigh"],
                    "description": "Claude-coordinator ONLY: Gemini 4 thinking level for brainstorming (`low` | `medium` | `high` | `xhigh`; Carbon maxes at `high`).",
                },
                "gemini_writing_family": {
                    "type": "string",
                    "enum": ["hydrogen", "neon", "carbon"],
                    "description": "Claude-coordinator ONLY: Gemini 4 family for article/prose writing (`hydrogen` | `neon` | `carbon`).",
                },
                "gemini_writing_effort": {
                    "type": "string",
                    "enum": ["low", "medium", "high", "xhigh"],
                    "description": "Claude-coordinator ONLY: Gemini 4 thinking level for article writing (`low` | `medium` | `high` | `xhigh`).",
                },
                "gemini_frontend_family": {
                    "type": "string",
                    "enum": ["hydrogen", "neon", "carbon"],
                    "description": "Claude-coordinator ONLY: Gemini 4 family for web frontend copywriting & co-aesthetic design (`hydrogen` | `neon` | `carbon`).",
                },
                "gemini_frontend_effort": {
                    "type": "string",
                    "enum": ["low", "medium", "high", "xhigh"],
                    "description": "Claude-coordinator ONLY: Gemini 4 thinking level for web frontend copy & co-aesthetics (`low` | `medium` | `high` | `xhigh`).",
                },
                "gemini_unified_family": {
                    "type": "string",
                    "enum": ["hydrogen", "neon", "carbon"],
                    "description": "Claude-coordinator ONLY: Optional shortcut to set all 3 Gemini roles to the same Gemini 4 family.",
                },
                "gemini_unified_effort": {
                    "type": "string",
                    "enum": ["low", "medium", "high", "xhigh"],
                    "description": "Claude-coordinator ONLY: Optional shortcut to set all 3 Gemini roles to the same thinking level.",
                },
                "gemini_brainstorm_variants": {
                    "type": "integer",
                    "minimum": 2,
                    "maximum": 6,
                    "description": "Claude-coordinator ONLY: Default number of divergent creative directions Gemini proposes (2-6).",
                },
                "gemini_style_note": {
                    "type": "string",
                    "description": "Claude-coordinator ONLY: Optional personal prose/copy style instruction appended when delegating to Gemini 4.",
                },
            },
        },
        "_meta": PANE_META,
    },
    {
        "name": "app_get_gpt_settings",
        "description": "App-only endpoint to fetch current GPT & Gemini subagent settings and available Codex models.",
        "inputSchema": {"type": "object", "properties": {}},
        "_meta": APP_ONLY_META,
    },
    {
        "name": "app_save_gpt_settings",
        "description": "App-only endpoint to persist updated GPT & Gemini subagent settings.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "model": {"type": "string"},
                "preflight_model": {"type": "string"},
                "execute_model": {"type": "string"},
                "review_model": {"type": "string"},
                "computer_use_model": {"type": "string"},
                "fast_mode": {"type": "boolean"},
                "reasoning_effort": {"type": "string"},
                "preflight_effort": {"type": "string"},
                "execute_effort": {"type": "string"},
                "review_effort": {"type": "string"},
                "computer_use_effort": {"type": "string"},
                "gemini_brainstorm_family": {"type": "string"},
                "gemini_brainstorm_effort": {"type": "string"},
                "gemini_writing_family": {"type": "string"},
                "gemini_writing_effort": {"type": "string"},
                "gemini_frontend_family": {"type": "string"},
                "gemini_frontend_effort": {"type": "string"},
                "gemini_unified_family": {"type": "string"},
                "gemini_unified_effort": {"type": "string"},
                "gemini_brainstorm_variants": {"type": "integer"},
                "gemini_style_note": {"type": "string"},
            },
        },
        "_meta": APP_ONLY_META,
    },
]

RESOURCES = [
    {
        "uri": APP_URI,
        "name": "GPT Engine Settings",
        "description": "Interactive settings panel for GPT (Codex) model, reasoning effort, and Fast mode.",
        "mimeType": "text/html;profile=mcp-app",
        "_meta": {"ui": {"prefersBorder": False}},
    }
]


def build_settings_payload(w) -> Dict[str, Any]:
    cfg = w.load_settings()
    models = w.list_available_models()
    mods = cfg.get("models", {})
    eff = cfg.get("reasoning_effort", {})
    gem = cfg.get("gemini_subagent", {})
    style_note = gem.get("style_note") or "(none)"
    summary = (
        f"Synergy Settings ({w.get_settings_path()}):\n\n"
        f"[1] GPT (Codex) — Active under BOTH coordinators (Fast={'ON' if cfg['fast_mode'] else 'OFF'}):\n"
        f"- Preflight: `{mods.get('preflight', cfg['model'])}` ({eff.get('preflight')})\n"
        f"- Execute: `{mods.get('execute', cfg['model'])}` ({eff.get('execute')})\n"
        f"- Review: `{mods.get('review', cfg['model'])}` ({eff.get('review')})\n"
        f"- Computer-Use: `{mods.get('computer_use', cfg['model'])}` ({eff.get('computer_use')})\n\n"
        f"[2] Gemini 4 — Active ONLY under Claude coordinator:\n"
        f"- Brainstorm: `gemini-4-{gem.get('brainstorm_family', 'neon')}-{gem.get('brainstorm_effort', 'medium')}` (variants={gem.get('brainstorm_variants', 3)})\n"
        f"- Writing: `gemini-4-{gem.get('writing_family', 'hydrogen')}-{gem.get('writing_effort', 'high')}`\n"
        f"- Frontend: `gemini-4-{gem.get('frontend_family', 'neon')}-{gem.get('frontend_effort', 'medium')}`\n"
        f"- Style Note: {style_note}"
    )
    structured = {
        "settings": cfg,
        "settings_path": str(w.get_settings_path()),
        "available_models": models,
    }
    return {
        "content": [{"type": "text", "text": summary}],
        "structuredContent": structured,
        "isError": False,
    }


def format_tool_result(res: Dict[str, Any]) -> Dict[str, Any]:
    is_err = not res.get("ok", False)
    rt = res.get("runtime") or {}
    rt_badge = ""
    if rt:
        tier_str = "Fast" if rt.get("fast_mode") else "Standard"
        rt_badge = f"> *[GPT Runtime: `{rt.get('model')}` · effort=`{rt.get('reasoning_effort')}` · mode=`{tier_str}`]*\n\n"
    if is_err:
        text = f"{rt_badge}GPT Worker Execution Failed:\n{res.get('error') or res.get('report') or 'Unknown error'}"
        if res.get("stderr_tail"):
            text += f"\n\nStderr:\n{res['stderr_tail']}"
    else:
        text = rt_badge + res.get("report", "(Empty report)")
    return {
        "content": [{"type": "text", "text": text}],
        "isError": is_err,
    }


def handle_call_tool(params: Dict[str, Any]) -> Dict[str, Any]:
    name = params.get("name")
    args = params.get("arguments") or {}
    w = _worker()

    if name in ("gpt_settings", "app_get_gpt_settings", "app_save_gpt_settings"):
        has_updates = any(
            k in args and args[k] is not None
            for k in (
                "model",
                "preflight_model",
                "execute_model",
                "review_model",
                "computer_use_model",
                "fast_mode",
                "reasoning_effort",
                "preflight_effort",
                "execute_effort",
                "review_effort",
                "computer_use_effort",
                "gemini_brainstorm_family",
                "gemini_brainstorm_effort",
                "gemini_writing_family",
                "gemini_writing_effort",
                "gemini_frontend_family",
                "gemini_frontend_effort",
                "gemini_unified_family",
                "gemini_unified_effort",
                "gemini_brainstorm_variants",
                "gemini_style_note",
            )
        )
        if name == "app_save_gpt_settings" or has_updates:
            w.save_settings(args)
        return build_settings_payload(w)

    if name == "gpt_preflight_factcheck":
        res = w.run_gpt_task(
            mode="preflight",
            goal=args.get("goal", ""),
            context=args.get("proposed_spec_or_draft", ""),
            unverified_assumptions=args.get("unverified_assumptions", ""),
            cwd=args.get("cwd"),
            sandbox="read-only",
            enable_search=bool(args.get("enable_search", True)),
            timeout_sec=165,
        )
        return format_tool_result(res)

    if name == "gpt_execute_task":
        use_comp = bool(args.get("use_computer", False))
        mode = "computer_use" if use_comp else "execute"
        req_timeout = int(args.get("timeout_sec") or 165)
        res = w.run_gpt_task(
            mode=mode,
            goal=args.get("goal", ""),
            context=args.get("context", ""),
            unverified_assumptions=args.get("unverified_assumptions", ""),
            acceptance_criteria=args.get("acceptance_criteria", ""),
            cwd=args.get("cwd"),
            enable_search=True,
            timeout_sec=min(req_timeout, 170),
        )
        return format_tool_result(res)

    if name == "gpt_strict_review":
        if args.get("git_diff_only"):
            res = w.run_git_review(
                cwd=args.get("cwd"),
                instructions=args.get("review_focus", ""),
                base_branch=args.get("base_branch"),
                timeout_sec=165,
            )
        else:
            res = w.run_gpt_task(
                mode="review",
                goal=args.get("review_focus", ""),
                context=args.get("content_or_context", ""),
                cwd=args.get("cwd"),
                sandbox="read-only",
                enable_search=bool(args.get("enable_search", False)),
                timeout_sec=165,
            )
        return format_tool_result(res)

    raise ValueError(f"Unknown tool: {name}")


def handle_read_resource(params: Dict[str, Any]) -> Dict[str, Any]:
    uri = params.get("uri")
    if uri != APP_URI:
        raise ValueError(f"Unknown resource URI: {uri}")
    html_text = UI_HTML_PATH.read_text(encoding="utf-8")
    return {
        "contents": [
            {
                "uri": APP_URI,
                "mimeType": "text/html;profile=mcp-app",
                "text": html_text,
                "_meta": {"ui": {"prefersBorder": False}},
            }
        ]
    }


class Transport:
    def __init__(self) -> None:
        self.use_content_length = False

    def read_message(self) -> Optional[Dict[str, Any]]:
        while True:
            line = sys.stdin.buffer.readline()
            if not line:
                return None
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.lower().startswith(b"content-length:"):
                self.use_content_length = True
                length = int(stripped.split(b":", 1)[1].strip())
                while True:
                    hdr = sys.stdin.buffer.readline()
                    if not hdr or hdr in (b"\r\n", b"\n"):
                        break
                body = sys.stdin.buffer.read(length)
                return json.loads(body.decode("utf-8"))
            else:
                return json.loads(stripped.decode("utf-8"))

    def write_message(self, payload: Dict[str, Any]) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if self.use_content_length:
            header = f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii")
            sys.stdout.buffer.write(header + raw)
        else:
            sys.stdout.buffer.write(raw + b"\n")
        sys.stdout.buffer.flush()


def main() -> None:
    transport = Transport()
    while True:
        try:
            msg = transport.read_message()
            if msg is None:
                break
        except Exception as exc:
            sys.stderr.write(f"[gpt-mcp-server] Parse error: {exc}\n")
            sys.stderr.flush()
            continue

        method = msg.get("method")
        msg_id = msg.get("id")
        params = msg.get("params") or {}

        if msg_id is None:
            continue

        try:
            if method == "initialize":
                client_proto = params.get("protocolVersion") or "2025-03-26"
                result = {
                    "protocolVersion": client_proto,
                    "capabilities": {
                        "tools": {},
                        "resources": {},
                    },
                    "serverInfo": {
                        "name": "model-synergy-gpt-bridge",
                        "version": "1.2.0",
                    },
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                result = handle_call_tool(params)
            elif method == "resources/list":
                result = {"resources": RESOURCES}
            elif method == "resources/read":
                result = handle_read_resource(params)
            else:
                transport.write_message({
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "error": {"code": -32601, "message": f"Method not found: {method}"},
                })
                continue

            transport.write_message({
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": result,
            })
        except Exception as exc:
            sys.stderr.write(f"[gpt-mcp-server] Handler error: {traceback.format_exc()}\n")
            sys.stderr.flush()
            transport.write_message({
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32603, "message": str(exc)},
            })


if __name__ == "__main__":
    main()
