# Adaptive Model Synergy (`model-synergy` v2.1)

根据你在 Antigravity 输入框下方选择的模型，**自动切换主控工作流**（甚至支持在同一段对话中途切换模型即时变阵）：

- **当你选择 `Claude`（如 Claude Opus 5.5）** -> 自动运行 **Mode A：Claude 主控三模型工作流**（`Claude 统筹审美与筛除幻觉` + `Gemini 脑暴与自然文风` + `GPT 研发/操控/审查`）。
- **当你选择 `Gemini`（如 Gemini Neon / Carbon / Pro）** -> 自动运行 **Mode B：Gemini 主控双闭环工作流**（`Gemini 沟通脑暴与执笔` + `GPT 前置防幻觉预审/研发/审查`）。

---

## 一、 两种主控模式的自动分工差异

| 环节 | 当你在 App 中选择 **Claude** 时（Mode A） | 当你在 App 中选择 **Gemini** 时（Mode B） |
| :--- | :--- | :--- |
| **主控沟通与小改动** | Claude 负责意图理解、统筹规划、前端 UI 审美与 <20 行小改动 | Gemini 负责“说人话”沟通、创意收敛与 <15 行零事实风险小改动 |
| **Gemini 创意与写作路由** | Claude 显式调用 `gemini-muse` 子智能体（强制传 `Model="flash"` 或 `"pro"` 跨模型唤醒 Gemini） | Gemini 主控直接执笔（或派生 `flash` 子智能体多路发散后自己收敛） |
| **防幻觉机制** | Claude 先亲自鉴别并筛掉 Gemini 脑暴中的幻觉，再翻译成 GPT Spec（外部事实存疑时调 `gpt_preflight_factcheck`） | 强制开启双闭环：将存疑 API/事实列入 `unverified_assumptions`，先经 `gpt_preflight_factcheck` 打假再执行 |
| **写作风格隔离墙** | `gemini-muse` 100% 把控文风 -> GPT 仅做纯事实核查 -> Claude 剥离审稿腔，仅把纯事实差值传回 `gemini-muse` 微创定稿 | Gemini 100% 把控文风 -> GPT 仅做纯事实核查 -> Gemini 锚定原稿语感，仅做外科手术式事实替换 |
| **硬核执行与终审验收** | GPT 执行（编码 / 科研 / `use_computer`）+ 独立审查 -> Claude 终审验收交付 | GPT 执行（编码 / 科研 / `use_computer`）+ 独立审查 -> Gemini 验收并通俗总结交付 |

---

## 二、 独立隔离的 GPT (Codex) 设置面板

所有后台调用统一使用 **Codex** 引擎，配置独立保存在插件目录 `settings.json` 中，每次调用通过 `-m`、`-c model_reasoning_effort=...`、`-c service_tier=...` 强制覆盖，**彻底不受 `~/.codex/config.toml` 影响**。

- 打开方式：右侧辅助边栏 `+` -> **`GPT Settings`**、左侧全局导航栏 **`GPT Settings`**，或直接在对话中让主控调用 `gpt_settings`。
