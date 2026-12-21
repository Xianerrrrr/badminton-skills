# 羽毛球双打复盘

[badminton-replay-platform](skills/badminton-replay-platform/SKILL.md) 用双打录像为四名球员提供逐回合点评，支持独立复核、本机回放和统计。球局保存在安装电脑上。仓库只提供技能、工具、示例和空白模板。

## 在另一台电脑安装

确保那台电脑上的 Git 可以读取这个私有仓库。把下面这段话交给 Codex。

> 请使用 $skill-installer 从 GitHub 私有仓库 Xianerrrrr/badminton-skills 的 main 分支安装 skills/badminton-replay-platform 到当前用户。先检查 Python 3.10+ 和 FFmpeg。如果已存在同名技能或球局库，请保留原件。安装后进入已安装的技能目录，按下方说明初始化，验证 status 和 plan --help，告诉我球局库路径。

如果已经把仓库下载到本机，也可以在仓库根目录执行下面的命令。两种安装方式任选一种。

```sh
python3 -B -X utf8 skills/badminton-replay-platform/install.py
```

## 初始化与验证

使用 $skill-installer 安装后，进入已安装的技能目录，首次执行以下命令。使用 install.py 时会自动完成第一步。Windows 可将 python3 换为 py -3。

```sh
python3 -B scripts/replay_library.py init
python3 -B scripts/replay_library.py status
python3 -B scripts/replay_library.py plan --help
```

首次安装会创建空白项目，默认保存在 `~/Documents/Codex/BadmintonReplay`。如果需要自定义位置，先看[安装说明](skills/badminton-replay-platform/安装说明.md)。处理录像前请确保 `ffmpeg -version` 可用。

在新对话里输入以下内容并提供录像。如果技能没有出现，重启 Codex。

> $badminton-replay-platform 帮我复盘这批双打录像，先和我确认四名球员。

## 后续更新

更新前备份技能目录和项目。安装器会保留已有目录。更新技能时还要对照项目内的工具版本，单独合并工具变更，保留原片、名单、草稿和球局库。不要把复盘项目放入本仓库。
