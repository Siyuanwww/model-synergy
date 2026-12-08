---
name: multi-model-synergy
description: >-
  Adaptive Multi-Model Synergy workflow that automatically switches orchestration
  strategy based on the user's selected model in the app: runs Claude Master Mode
  (Claude Master Planning + Claude/Gemini Co-Aesthetics + Gemini 4 Hydrogen/Neon/Carbon
  Brainstorm/Writing/Web-Copy + GPT Engineering/Review) when Claude is selected, and
  Gemini Master Mode (Gemini + GPT dual-loop) when Gemini is selected.
---

# Adaptive Multi-Model Synergy Workflow (Claude / Gemini Auto-Switching)

## Step 0: Detect Active Host Model & Select Coordinator Mode

Check which model you are currently running on (including any `<USER_SETTINGS_CHANGE>` metadata):

- **Active Model is `Claude` (e.g., Claude Opus 5.5)** -> Execute **`[Mode A: Claude Master Coordinator]`** (`Claude` + `Gemini 4` + `GPT`).
- **Active Model is `Gemini` (e.g., Gemini 4 Hydrogen / Neon / Carbon)** -> Execute **`[Mode B: Gemini Master Coordinator]`** (`Gemini` + `GPT`).

---

## 1. Side-by-Side Mode Comparison

| Workflow Stage | `[Mode A]` User Selected **Claude** (`Claude + Gemini 4 + GPT`) | `[Mode B]` User Selected **Gemini** (`Gemini + GPT` — Original 2-Model Workflow) |
| :--- | :--- | :--- |
| **1. Overall Planning & Small Edits** | **Claude owns overall planning & orchestration**; clarifies intent proactively; handles trivial edits (<20 lines) directly | Gemini clarifies intent warmly; handles ONLY trivial Q&A, pure tone polish, or tiny (<15 lines) zero-risk tweaks directly |
| **2. Creative Brainstorming** | Claude calls `gemini_worker.py --kind brainstorm` (runs user's configured **Gemini 4 Hydrogen/Neon/Carbon + thinking tier**) | Gemini spawns `self` / `research` subagent (`Model="flash"` / `"inherit"`) for 3–5 divergent options, then converges itself |
| **3. Web Frontend Copy & Aesthetic Design** | **Joint Claude + Gemini Aesthetics**: Gemini (`--kind frontend_aesthetic`) designs vivid **web frontend copy** & creative visual/mood concepts; **Claude co-designs & finalizes aesthetics** (layout hierarchy, typography, color palette, design tokens) | Gemini drafts UX copy/concept -> GPT verifies feasibility & implements code + tests |
| **4. Anti-Hallucination & Spec Translation** | **Claude filters Gemini's hallucinations first** and translates into a clean GPT Spec (calls `gpt_preflight_factcheck` if external APIs/facts remain uncertain) | **Mandatory Dual-Loop**: 1) Gemini sends draft plan + `unverified_assumptions` to `gpt_preflight_factcheck` (read-only); 2) **Gemini digests preflight feedback and translates into the final precision Spec**; 3) Gemini dispatches final Spec to GPT |
| **5. Article Writing & Prose Style** | **Gemini 4 (`gemini_worker.py --kind writing`) owns 100% of prose style**; GPT checks facts only; Claude strips reviewer-speak and passes bare fact deltas to Gemini for surgical polish | **Gemini drafts & owns 100% of prose style**; GPT checks facts only; Gemini anchors to its original draft and surgically swaps falsified facts |
| **6. Coding / R&D / GUI / QA** | `gpt_execute_task` (and `use_computer=true` for GUI) -> `gpt_strict_review` -> **Claude final acceptance** | `gpt_execute_task` (and `use_computer=true` for GUI) -> `gpt_strict_review` -> **Gemini natural-language acceptance** |

---

## 2. Mode A Technical Playbook: How Claude Invokes Exact Gemini 4 Models

Why use `gemini_worker.py` instead of `invoke_subagent`?
- Built-in `invoke_subagent` only exposes legacy coarse tiers (`flash_lite`, `flash`, `pro`).
- `gemini_worker.py` calls Antigravity's official `ConversationService/CreateConversation` API with the exact **Gemini 4 model & thinking level** (`gemini-4-{hydrogen|neon|carbon}-{low|medium|high|xhigh}`) configured in `Synergy Settings` (`settings.json`), and auto-archives the transient child session after extracting its response.

### Invoking Gemini 4 from Claude (`BypassSandbox: true` required for local LS HTTP port):

1. **Write a clean JSON work order** to `<Artifact Directory Path>/scratch/gemini_order.json` (avoids shell-quoting issues with multiline copy/drafts):
   ```json
   {
     "kind": "frontend_aesthetic",
     "prompt": "为一款极简专注力 Web 应用设计全套前端文案（Hero 主副标题、核心卖点微文案、按钮与空状态提示），并提出 2-3 个独特的视觉色彩与排版氛围方向。",
     "context": "目标用户是科研人员与创作者，拒绝焦虑倒计时感。"
   }
   ```
   *(`kind` choices: `"brainstorm"`, `"writing"`, `"frontend_aesthetic"`)*

2. **Execute `gemini_worker.py`**:
   ```bash
   /usr/bin/python3 "$HOME/.gemini/config/plugins/model-synergy/scripts/gemini_worker.py" --spec-file /path/to/scratch/gemini_order.json
   ```

---

## 3. Web Frontend & Co-Aesthetic Workflow (Mode A: Claude + Gemini + GPT)

When building a webpage, frontend app, or interactive UI under Claude Master Mode:
1. **Claude Master Framing**: Clarify user goals, target audience, and functional scope.
2. **Gemini Frontend Copy & Aesthetic Co-Ideation**: Run `gemini_worker.py --kind frontend_aesthetic` to generate human, engaging web copywriting (headlines, microcopy, CTAs) and creative visual metaphors/mood directions.
3. **Claude Aesthetic Synthesis & Hallucination Filtering**:
   - Merge Gemini's best creative visual cues and authentic copy with **Claude's own strong aesthetic judgment** (defining exact CSS variables/design tokens, typography scale, grid/layout rhythm, contrast, and motion restraint).
   - Discard any impractical UI gimmicks or hallucinated browser APIs.
4. **GPT Engineering & QA**: Pass the complete Spec (exact Gemini copy + joint Claude/Gemini design tokens + technical requirements) to `gpt_execute_task`, review via `gpt_strict_review`, and have Claude perform final visual/functional acceptance.

---

## 4. Mode B Technical Playbook: Gemini Master Dual-Loop (`Preflight -> Gemini Re-Spec -> Execute`)

When running on **Gemini** (Mode B), GPT NEVER self-chains from preflight into execution:
1. **Gemini Drafts Initial Plan & Assumptions**: After clarifying user intent (and optional creative brainstorming), Gemini lists all uncertain technical APIs, OS behaviors, or factual claims in `unverified_assumptions`.
2. **GPT Preflight Only (`gpt_preflight_factcheck`)**: Runs in `read-only` mode and returns factual/feasibility findings back to Gemini.
3. **Gemini Translates into Precision Spec (Crucial Control Point)**:
   - Gemini reads GPT's preflight report, strips out any falsified assumptions, incorporates verified technical constraints while protecting the user's product/UX intent (clarifying with the user if a technical constraint forces a UX change), and writes the **definitive, zero-ambiguity Execution Spec**.
4. **GPT Executes Final Spec (`gpt_execute_task` -> `gpt_strict_review`)**: GPT executes strictly against Gemini's finalized Spec, runs tests/QA, and returns results to Gemini for acceptance and natural-language presentation.

---

## 5. Isolated Subagent Settings (`Synergy Settings` Panel)
Stored in `~/.gemini/config/plugins/model-synergy/settings.json` (open via right side pane `+` -> **Synergy Settings**, left global sidebar, or `gpt_settings({})`):
1. **GPT (Codex) Subagent Settings (Active in BOTH Mode A & Mode B)**: `model`, per-stage `reasoning_effort`, and `fast_mode` (`service_tier="priority"`), completely isolated from `~/.codex/config.toml`.
2. **Gemini 4 Subagent Settings (Active ONLY in Mode A / Claude Coordinator)**: Independent Gemini 4 family (`hydrogen` / `neon` / `carbon`) + thinking tier (`low` / `medium` / `high` / `xhigh`) for **Brainstorming**, **Article Writing**, and **Web Frontend Copy & Co-Aesthetics**, plus `brainstorm_variants` and `style_note`.
