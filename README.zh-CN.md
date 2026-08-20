# Codex Task Starter

[English](README.md)

把一句需求转换成安全、结构化的 Codex 工作区，并在条件允许时通过 `codex exec` 自动开始执行。

Codex Task Starter 刻意保持轻量：它不会擅自选择框架或生成千篇一律的项目模板，而是创建清晰的任务约定、持久的 Agent 指令和本地 Git 仓库，让 Codex 先检查环境，再选择合适的实现方式。

## 功能

- 默认创建 `~/Documents/Codex/YYYY-MM-DD/<任务短名>`。
- 保留中文及其他 Unicode 字符，同时移除跨平台不安全字符。
- 永不覆盖已有任务；重名时自动追加 `-2`、`-3`。
- 生成 `TASK.md`、`AGENTS.md`、`.gitignore`、`inputs/`、`work/` 和 `outputs/`。
- Git 可用时自动执行 `git init`。
- 使用明确的 `workspace-write` 沙箱启动 Codex。
- Codex 缺失或无法启动时，把提示词复制到系统剪贴板。
- 运行时只使用 Python 标准库。

## 环境要求

- Python 3.10 或更高版本。
- Git 可选，但建议安装。
- Codex CLI 可选；自动执行遵循 OpenAI 官方文档中的
  [`codex exec`](https://learn.chatgpt.com/docs/non-interactive-mode) 接口。

本项目为独立开源项目，与 OpenAI 不存在隶属或背书关系。

## 安装

使用 [pipx](https://pipx.pypa.io/) 从 GitHub 安装：

```bash
pipx install git+https://github.com/Richardast/codex-task-starter.git
```

或者安装本地源码：

```bash
git clone https://github.com/Richardast/codex-task-starter.git
cd codex-task-starter
pipx install .
```

## 快速开始

```bash
codex-start "做一个支持 CSV 导出的个人记账 CLI"
```

只生成任务包：

```bash
codex-start "整理一个发布说明生成器" --prepare-only
```

先预览，不写入任何文件：

```bash
codex-start "检查数据导出流程" --dry-run
```

交互补充目标、现有材料和验收标准：

```bash
codex-start "开发一个发布辅助工具" --guided
```

## 退出码

| 代码 | 含义 |
| ---: | --- |
| `0` | 工作区已生成、预览完成或 Codex 成功完成 |
| `1` | 输入无效或工作区创建失败 |
| `2` | 工作区已生成，但 Codex 不可用 |
| `3` | Codex 已启动，但执行失败 |

## 安全设计

- 用户输入始终作为单独的子进程参数传递，不拼接进 shell 命令。
- Codex 使用 `--sandbox workspace-write`，不会默认启用完全访问权限。
- 先在临时目录生成内容，再原子重命名为最终工作区。
- 不覆盖已有目录，清理范围仅限工具自己创建的临时目录。
- 提示词通过标准输入交给剪贴板工具。

## 开发与测试

```bash
python -m pip install -e ".[dev]"
python -m ruff check .
python -m ruff format --check src tests
python -m unittest discover -s tests -v
python -m build
```

更多信息请参阅 [CONTRIBUTING.md](CONTRIBUTING.md)、[SECURITY.md](SECURITY.md) 和
[ROADMAP.md](ROADMAP.md)。

## 关于 Codex for Open Source

公开一个仓库本身并不代表满足 Codex for Open Source 的审核条件。介绍本项目时只能使用真实的维护记录、真实使用情况和可验证的生态价值，不应伪造 stars、下载量或采用情况。

## 许可证

[MIT](LICENSE)
