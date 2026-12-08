#!/usr/bin/env python3
"""
Gemini 4 Subagent Runner for Claude Master Mode (via official Antigravity ConversationService API).

Why this exists:
Antigravity's built-in `invoke_subagent` tool schema restricts `Model` to coarse tier enums
(`inherit` | `flash_lite` | `flash` | `pro`), whereas the local Antigravity Language Server's
documented `product.v1.ConversationService/CreateConversation` API accepts exact Gemini 4
models AND thinking levels:
  - gemini-4-hydrogen-{low,medium,high,xhigh}
  - gemini-4-neon-{low,medium,high,xhigh}
  - gemini-4-carbon-{low,medium,high}

This script reads the user's configured Gemini 4 model + thinking level from the plugin's
`settings.json`, creates a dedicated child conversation via `ConversationService` (preserving
`ANTIGRAVITY_PROJECT_ID` and `ANTIGRAVITY_LS_ADDRESS` / `ANTIGRAVITY_CSRF_TOKEN` provided by
the agent shell), waits for completion, extracts the response from the child conversation's
transcript, and optionally archives the transient child conversation so the user's sidebar
stays clean.
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import gpt_worker  # noqa: E402


GEMINI_TASK_PREAMBLES = {
    "brainstorm": (
        "你是三模型协同工作流（Claude 主控统筹 + Gemini 创意文风审美 + GPT 硬核工程审查）中的 **Gemini 创意总监**。\n"
        "请充分发挥你思维灵活、擅长生活化类比与说人话的优势，提供差异化、有灵气、不落俗套的创意头脑风暴方案。\n"
        "注意：若涉及未 100% 证实的具体统计数字或外部技术细节，请随手标注 `[待核实: ...]` 供后续核查，不要编造引用。"
    ),
    "writing": (
        "你是三模型协同工作流中的 **Gemini 首席执笔作家**，100% 独占文章的语言风格、叙事节奏与人话质感。\n"
        "请用自然、生动、有呼吸感的人类语言撰写或微创修订文稿，严禁使用生硬的 AI 公文腔（如“综上所述”、“值得注意的是”、“赋能”）。\n"
        "若涉及不确定的客观数据或史实，请标注 `[待核实: ...]`；若是在事实核查后做修订，请只做外科手术式的事实替换，坚决保持原有语感。"
    ),
    "frontend_aesthetic": (
        "你是三模型协同工作流中的 **Gemini 前端文案与审美联合设计师**（与 Claude 主控共同完成网页/前端审美设计）。\n"
        "你的核心职责：\n"
        "1. **网页前端全套文案设计**：设计打动人心的 Hero 主副标题、功能区微文案（Microcopy）、按钮行动号召（CTA）、空状态/加载态人话提示，拒绝机械呆板的占位词。\n"
        "2. **视觉叙事与审美共创**：围绕用户场景提出富有创意的视觉隐喻、色彩情绪氛围、排版呼吸感与灵动微交互巧思，供 Claude 主控与它自身的结构审美融合定稿。"
    ),
}


def call_conversation_api(method: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    addr = os.environ.get("ANTIGRAVITY_LS_ADDRESS", "").strip()
    token = os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "").strip()
    if not addr or not token:
        raise RuntimeError(
            "ANTIGRAVITY_LS_ADDRESS or ANTIGRAVITY_CSRF_TOKEN is missing in environment. "
            "Run gemini_worker.py from Antigravity's run_command tool."
        )
    url = f"http://{addr}/product.v1.ConversationService/{method}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "x-antigravity-csrf-token": token,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"ConversationService/{method} HTTP {exc.code}: {body}") from exc


def resolve_gemini_model_id(
    task_kind: str,
    family_override: Optional[str] = None,
    effort_override: Optional[str] = None,
    raw_model_override: Optional[str] = None,
) -> Dict[str, Any]:
    cfg = gpt_worker.load_settings()
    gem = cfg.get("gemini_subagent", {})

    if raw_model_override and raw_model_override.strip():
        return {
            "model_id": raw_model_override.strip(),
            "variants": gem.get("brainstorm_variants", 3),
            "style_note": gem.get("style_note", ""),
        }

    key_prefix = {
        "brainstorm": "brainstorm",
        "writing": "writing",
        "frontend_aesthetic": "frontend",
    }.get(task_kind, "brainstorm")

    family = (family_override or gem.get(f"{key_prefix}_family") or "neon").strip().lower()
    effort = (effort_override or gem.get(f"{key_prefix}_effort") or "medium").strip().lower()

    # Carbon supports low / medium / high; Hydrogen & Neon support low / medium / high / xhigh
    if family == "carbon" and effort == "xhigh":
        effort = "high"
    if family not in ("hydrogen", "neon", "carbon"):
        family = "neon"
    if effort not in ("low", "medium", "high", "xhigh"):
        effort = "medium"

    return {
        "model_id": f"gemini-4-{family}-{effort}",
        "family": family,
        "effort": effort,
        "variants": int(gem.get("brainstorm_variants", 3)),
        "style_note": gem.get("style_note", ""),
    }


def extract_assistant_reply(app_data_dir: str, conv_id: str) -> str:
    tx_path = Path(app_data_dir) / "brain" / conv_id / ".system_generated" / "logs" / "transcript.jsonl"
    full_path = Path(app_data_dir) / "brain" / conv_id / ".system_generated" / "logs" / "transcript_full.jsonl"
    target = full_path if full_path.exists() else tx_path
    if not target.exists():
        return ""

    last_content = ""
    for line in target.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if obj.get("type") == "PLANNER_RESPONSE" and obj.get("content"):
            last_content = str(obj["content"]).strip()
    return last_content


def run_gemini_subagent(
    task_kind: str,
    prompt: str,
    context: str = "",
    family: Optional[str] = None,
    effort: Optional[str] = None,
    model_id: Optional[str] = None,
    keep_visible: bool = False,
    timeout_sec: int = 300,
) -> Dict[str, Any]:
    rt = resolve_gemini_model_id(
        task_kind=task_kind,
        family_override=family,
        effort_override=effort,
        raw_model_override=model_id,
    )
    chosen_model = rt["model_id"]
    preamble = GEMINI_TASK_PREAMBLES.get(task_kind, GEMINI_TASK_PREAMBLES["brainstorm"])

    blocks: List[str] = [preamble]
    if task_kind == "brainstorm":
        blocks.append(f"请默认提供 **{rt['variants']} 个差异化创意方向**（除非下方任务另有指定数量）。")
    if rt.get("style_note"):
        blocks.append(f"【用户个人文风与审美偏好叮嘱】：{rt['style_note']}")
    blocks.append("---\n### 核心任务\n" + prompt.strip())
    if context.strip():
        blocks.append("### 背景上下文 / 参考素材\n" + context.strip())
    blocks.append(
        "\n*(注：你是被主控智能体调用的后台专职创意/文风/前端文案子会话，请直接输出高质量方案或成稿正文，无需反问用户或调用写文件工具。)*"
    )
    full_prompt = "\n\n".join(blocks)

    create_req: Dict[str, Any] = {
        "title": f"[Gemini Muse · {task_kind}] {prompt.strip()[:36]}",
        "model": chosen_model,
        "tags": ["model-synergy", "gemini-muse", task_kind],
        "prompt": [{"text": full_prompt}],
    }
    proj_id = os.environ.get("ANTIGRAVITY_PROJECT_ID", "").strip()
    if proj_id and proj_id != "outside-of-project":
        create_req["projectId"] = proj_id

    created = call_conversation_api("CreateConversation", create_req)
    conv_id = created.get("conversation", {}).get("id")
    if not conv_id:
        return {"ok": False, "error": f"Failed to create Gemini conversation: {created}"}

    app_data = os.environ.get("ANTIGRAVITY_APP_DATA_DIR") or os.path.expanduser("~/.gemini/antigravity")
    deadline = time.monotonic() + timeout_sec
    final_state = "RUN_STATE_RUNNING"

    try:
        while time.monotonic() < deadline:
            time.sleep(1.2)
            info = call_conversation_api("GetConversation", {"conversationId": conv_id})
            final_state = info.get("state", {}).get("runState", "")
            if final_state == "RUN_STATE_IDLE":
                break
            if final_state == "RUN_STATE_CANCELLING":
                break

        reply = extract_assistant_reply(app_data, conv_id)
        if not keep_visible:
            try:
                call_conversation_api(
                    "UpdateConversation",
                    {"conversationId": conv_id, "annotations": {"archived": True}},
                )
            except Exception:
                pass

        if final_state != "RUN_STATE_IDLE" and not reply:
            return {
                "ok": False,
                "model": chosen_model,
                "conversation_id": conv_id,
                "error": f"Gemini 4 conversation timed out in state {final_state} after {timeout_sec}s.",
            }
        return {
            "ok": True,
            "model": chosen_model,
            "task_kind": task_kind,
            "conversation_id": conv_id,
            "reply": reply,
        }
    except Exception as exc:
        return {
            "ok": False,
            "model": chosen_model,
            "conversation_id": conv_id,
            "error": str(exc),
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Invoke exact Gemini 4 models (Hydrogen / Neon / Carbon + thinking effort) via ConversationService.")
    parser.add_argument(
        "--kind",
        choices=["brainstorm", "writing", "frontend_aesthetic"],
        default="brainstorm",
        help="Gemini collaboration role.",
    )
    parser.add_argument("--prompt", default="", help="Task prompt for Gemini 4.")
    parser.add_argument("--context", default="", help="Optional context or draft to revise.")
    parser.add_argument("--family", choices=["hydrogen", "neon", "carbon"], default=None, help="Override Gemini 4 family.")
    parser.add_argument("--effort", choices=["low", "medium", "high", "xhigh"], default=None, help="Override Gemini 4 thinking tier.")
    parser.add_argument("--model-id", default=None, help="Exact model ID override (e.g. gemini-4-neon-high).")
    parser.add_argument("--spec-file", default=None, help="Optional JSON file containing prompt/context/kind.")
    parser.add_argument("--keep-visible", action="store_true", help="Do not auto-archive child conversation.")
    parser.add_argument("--timeout", type=int, default=300, help="Timeout in seconds.")
    parser.add_argument("--json", action="store_true", help="Output JSON.")

    args = parser.parse_args()
    if args.spec_file:
        spec = json.loads(Path(args.spec_file).read_text(encoding="utf-8"))
        args.kind = spec.get("kind", args.kind)
        args.prompt = spec.get("prompt", args.prompt)
        args.context = spec.get("context", args.context)
        args.family = spec.get("family", args.family)
        args.effort = spec.get("effort", args.effort)
        args.model_id = spec.get("model_id", args.model_id)

    prompt_text = args.prompt.strip()
    if not prompt_text and not sys.stdin.isatty():
        prompt_text = sys.stdin.read().strip()
    if not prompt_text:
        parser.error("--prompt (or stdin / --spec-file) is required.")

    res = run_gemini_subagent(
        task_kind=args.kind,
        prompt=prompt_text,
        context=args.context,
        family=args.family,
        effort=args.effort,
        model_id=args.model_id,
        keep_visible=args.keep_visible,
        timeout_sec=args.timeout,
    )

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        if res.get("ok"):
            print(f"> *[Gemini 4 Runtime: `{res['model']}` · role=`{res['task_kind']}` · conv=`{res['conversation_id']}`]*\n")
            print(res.get("reply", ""))
        else:
            print(f"[Gemini Worker Error] {res.get('error')}", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()
