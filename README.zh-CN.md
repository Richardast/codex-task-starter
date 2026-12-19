# Codex Task Starter

[English](README.md)

把一句需求变成独立 Git worktree、可恢复的任务记录和可选的 `codex exec` 执行；完成后只在安全检查全部通过时清理 worktree。

这是一个轻量、local-first、运行时零第三方依赖的 Codex 任务层，不打算替代通用 worktree 管理器、任务看板、PR 机器人或多代理编排框架。

## 什么时候用

只需在独立工作区跑一次 Codex 时，可以用 Codex 自带的 `codex exec --worktree`。需要分几次完成、审核或交接任务时，本工具会在 worktree 外保存任务说明、准确的会话 ID 和运行日志，并在清理前检查 Git 状态。仅用 Git 和 Python 就能准备、查看和收尾。
[Codex CLI 命令参考](https://learn.chatgpt.com/docs/cli/reference#codex-exec)

## 安装要求

- Python 3.10+
- 仓库任务需要 Git
- 只有自动执行时才需要 [Codex CLI](https://learn.chatgpt.com/docs/codex/cli)

```bash
pipx install git+https://github.com/Richardast/codex-task-starter.git
```

源码安装：

```bash
git clone https://github.com/Richardast/codex-task-starter.git
cd codex-task-starter
pipx install .
```

创建任务前，可以先做只读诊断；该命令不会运行 Codex，也不会消耗 Codex 额度：

```bash
codex-start doctor --repo .
codex-start doctor --repo . --share
```

`--share` 会删除仓库路径、可执行文件路径、命令内容和原始错误信息。详细的 `--json` 输出可能包含本地路径，不应未经检查直接公开。

## 独立验证

[五分钟验证清单](VALIDATION.md)可以在真实 Git 仓库中检查创建、查看和安全清理流程，全程不运行 `codex exec`、不消耗 Codex 额度。独立用户可以通过
[真实场景验证表单](https://github.com/Richardast/codex-task-starter/issues/new?template=real_world_validation.yml)
提交结果；维护者自己的测试、star 和自动生成报告不会被冒充为采用证据。

## 仓库任务流

在仓库任意子目录运行，或显式传入路径：

```bash
codex-start start "增加 CSV 导出和回归测试" --repo . --prepare-only
```

会在 `~/Documents/Codex/YYYY-MM-DD/<仓库名>-<任务短名>` 创建：

```text
任务目录/
├── TASK.md
├── task.json
├── logs/
└── workspace/       # 位于唯一 codex/<短名> 分支的 Git worktree
```

去掉 `--prepare-only` 后，完整任务合同只通过 stdin 交给：

```text
codex exec --sandbox workspace-write --json -
```

查看、启动和恢复：

```bash
codex-start list
codex-start list --json
codex-start show 2026-08-24/my-repo-csv-export
codex-start resume 2026-08-24/my-repo-csv-export
codex-start resume 2026-08-24/my-repo-csv-export "继续补异常场景测试"
```

`show` 会显示保存的会话 ID，`resume` 按该 ID 恢复。对于 0.4 以前已运行的任务，或首次执行中断、来不及保存 ID 的任务，先通过 Codex 或任务日志确认原会话 ID，再执行 `codex-start resume TASK-ID --session-id UUID`。恢复时仍使用任务对应的工作区和 `workspace-write`。

你审核、提交并合并任务分支后，再执行：

```bash
codex-start finish 2026-08-24/my-repo-csv-export
```

`finish` 会检查 tracked、untracked、ignored 文件、子模块、当前分支及合并祖先关系。任何一项不满足都会返回退出码 `4`，完整保留 worktree、分支和任务记录；工具不提供 force。worktree 已删除但分支删除失败时，会记录部分完成并给出恢复命令。

默认拒绝脏源仓库。显式使用 `--allow-dirty-source` 时，只从已提交基线创建 worktree，未提交改动不会复制。使用 `--base REF` 可指定其他基线；detached HEAD 必须显式指定基线。

`show`、`resume` 和 `finish` 优先匹配完整任务 ID。比如创建 `2026-12-19/review-2` 后，仍可用 `2026-12-19/review` 操作第一个任务。也可以使用唯一的任务名或 ID 前缀。跨日期重名时，请使用 `codex-start list` 列出的完整 ID。

## 原有独立任务

v0.1 的调用方式保持兼容：

```bash
codex-start "做一个支持 CSV 导出的个人记账 CLI" --prepare-only
```

独立任务仍生成 `TASK.md`、`AGENTS.md`、`.gitignore`、`inputs/`、`work/`、`outputs/` 和 `logs/`。v0.1 旧目录继续可用，但因为没有版本化 `task.json`，v0.2 不会猜测或自动导入它们。

其他示例：

```bash
codex-start start "检查导出逻辑" --repo C:\src\my-app --base main
codex-start start "整理发布说明" --root D:\CodexTasks --prepare-only
codex-start start "规划数据迁移" --guided
codex-start start "只看预览" --repo . --dry-run
codex-start start "指定 CLI" --runner C:\tools\codex.exe
```

## 安全边界和降级行为

- Git 和 Codex 都使用参数数组调用，不经过 shell。
- 需求及恢复要求只通过 stdin 传给 Codex。
- 固定使用 `workspace-write`，不自动切换完全访问权限。
- `task.json` 采用版本化 schema 和原子替换。终端实时显示 Codex 消息与命令，`logs/` 保存原始事件及错误输出，其中可能包含任务内容。
- 创建失败只回滚本次拥有的目录和分支；无法确认的数据一律保留。
- 仓库模式不在 worktree 中创建或覆盖 `AGENTS.md`，会继承项目原有说明。
- 不自动 fetch、push、commit、merge、开 PR 或操作远程仓库。

当前 Codex 沙箱可能限制 linked worktree 的部分 Git 元数据操作；推荐让 Codex 修改和测试，由用户审核、提交和合并。参见官方 [Git worktree 文档](https://learn.chatgpt.com/docs/environments/git-worktrees)。

Codex 缺失、权限拒绝或版本检查失败时，任务包不会丢失；工具会尝试通过 Windows、macOS、Wayland/X11 剪贴板复制提示词。Windows 如果 PATH 命中 ChatGPT Desktop 包内不可执行的 `codex.exe`，错误会提示安装独立 Codex CLI 或使用 `--runner PATH`。

## 退出码

| 代码 | 含义 |
| ---: | --- |
| `0` | 生成、预览、安全完成或 Codex 执行成功 |
| `1` | 启动器、输入、Git、manifest 或部分清理错误 |
| `2` | 任务已生成，但 Codex 不可用 |
| `3` | Codex 已启动但非零退出 |
| `4` | 安全清理被拒绝，数据已保留 |

## 开发

```bash
python -m pip install -e ".[dev]"
python -m ruff check .
python -m ruff format --check src tests
python -m unittest discover -s tests -v
python -m build
```

CI 在 Windows、macOS、Linux 的 Python 3.10 和 3.14 上运行完整检查，并安装构建出的 wheel 验证命令入口。另见 [CHANGELOG.md](CHANGELOG.md)、[CONTRIBUTING.md](CONTRIBUTING.md)、[SECURITY.md](SECURITY.md)、[SUPPORT.md](SUPPORT.md) 和 [ROADMAP.md](ROADMAP.md)。

## 关于 Codex for Open Source

公开仓库本身不能保证入选。未来如申请，只应使用真实维护、真实使用和可验证的生态价值，不伪造 stars、下载量或采用记录。本项目为独立开源项目，与 OpenAI 不存在隶属或背书关系。

## 许可证

[MIT](LICENSE)
