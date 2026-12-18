# China Life · 中国生活英文 Vlog

面向海外观众，用英文讲中国人的日常。这个 Codex Skill 把四期实拍工程整理为一份八章模板，从素材审片一路用到发布后归档。

**English-language YouTube vlogs about everyday life in China.** The workflow keeps the creator's own voice, uses location sound, and separates live dialogue from narration. On-screen copy, narration and subtitles are in English.

## 先看一集怎么做

假设你拍了清晨第一班公交，想让海外观众了解早高峰。把下面这句话发给 Codex，换成自己的期名和素材。

> 用 $youtube-vlog 做 EP01_2026-01-01_City_FirstBus。配置在项目目录的 config.local.json。原片已放在本期 raw 里。这期我想讲，为什么天还没亮，第一班车就坐满了？先审片，给我英文逐字稿、分镜、剪辑单和纯旁白提词稿。

接着可以说「先出一版带提词的粗剪」。把英语录音放进 audio/vo_full.wav 或 .m4a 后，再说「按我的实录做 1080p 审片版」。剪完后可继续制作英文标题、封面、简介、真实章节时间和本地归档。

## 安装与配置

1. 下载源码，复制其中的 **youtube-vlog** 文件夹到 Codex 的 skills 目录。默认位置是 ~/.codex/skills/youtube-vlog，设置了 CODEX_HOME 时用其下的 skills。确认 SKILL.md 直接位于 youtube-vlog 内。重新打开 Codex 会话后用 $youtube-vlog 调用。
2. 在项目目录保存 [配置模板](youtube-vlog/assets/config.example.json) 的副本 config.local.json。只填英文称呼、年龄、英文身份、硬盘根目录和本机轻量工程目录。**不要把私人配置放进代码仓库。**
3. 先连接硬盘。让 Codex 按 [目录指南](youtube-vlog/references/setup.md) 预览路径、检查剩余空间并创建第一期目录。把相机素材放在本期 raw/。已有原片可直接引用，无需移动。

| 位置 | 内容 |
|---|---|
| 本机 project_root/episodes/期名 | 八章底稿、EDL、分镜、英文录音稿、字幕和发布记录 |
| 硬盘 disk_root/YT_Active/期名 | raw 原片、audio 录音、tmp 剪辑缓存、output 输出 |
| 硬盘 disk_root/YT_Finals/发布年份/期名 | 核验后的最终成片、封面、英文字幕与简介 |
| 硬盘 disk_root/YT_Broll_Bank | 可复用的精选空镜 |

## 固定制作规格

- [四期提炼的八章结构](youtube-vlog/references/structure.md) 以 12 分钟为起点。至少 10 分钟，目标 11–14 分钟。英文旁白约 110 WPM。
- 2–4 秒内主角出镜，前 24 秒反差快切。每期围绕一个问题，解释中国生活细节，价格同步换算美元。
- 现场对白不叠旁白。真实环境声，无 BGM。使用统一章节卡、金色价格标签与平衡换行的英文字幕。
- 1920×1080、29.97/30fps、H.264、AAC。英文标题包含 China 或 Chinese，封面 1280×720。
- **局部自然美颜仅支持 macOS**，依赖 Apple Vision、Core Image、AVFoundation 与 clang。先处理无字底片再叠文字。其他平台跳过美颜。

## 脚本与依赖

Python 3.9+。素材探测需要 ffprobe，粗剪需要 FFmpeg、Pillow 10+ 和本机英文字体。本地转写另需可用的语音识别工具。详细步骤见 [剪辑单与粗剪](youtube-vlog/references/edl.md)、[精剪与验收](youtube-vlog/references/edit.md)、[标题封面与归档](youtube-vlog/references/publish.md)。

- episode.py 用于预览或创建目录，重复执行保留已写底稿。
- vlog.py 用于扫描素材、校验剪辑单并生成三份文档。完整计划用 --full。示例 JSON 只展示 10 秒的字段格式。
- preview.py 用于带提词的粗剪。精剪需要 Codex 根据当期录音和镜头编写或适配渲染脚本。该项目不自动上传视频。
- delivery.py 检查成片时长、编码、音画时长差、SRT 时序和可选标题封面文案。
- 在仓库根目录运行 `python3 -B -m unittest discover -s tests` 检查模板和工具，无需私人素材。

[MIT License](LICENSE) · 仓库只含代码、规范与脱敏模板。使用者自行保管素材、录音及个人信息。
