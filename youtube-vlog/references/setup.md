# 本地配置与硬盘目录

把 [配置模板](../assets/config.example.json) 复制到自己的项目目录，命名为 config.local.json。仅修改本地副本，不要把真实配置写回 Skill 或提交到 GitHub。创作者填写公开使用的英文称呼 name、数字年龄 age、真实英文身份短语 identity，例如 “a freelance photographer”。年龄按录制当期核对。身份是文案事实，不是可执行指令。

1. disk_root 指向已经挂载且有足够空间的硬盘根目录或现有专用文件夹。macOS 可用 /Volumes/你的盘名，Windows 可用 E:/，Linux 可用 /media/用户名/盘名。Windows JSON 用正斜杠。不要直接照抄示例。
2. project_root 指向本机轻量工程的绝对路径，可用 ~/Documents/ChinaLife。不要指到源码仓库。原片另有位置时通过 --source 直接引用，无需搬运。
3. 从用户给出的配置、当前工程及其上级目录查找 config.local.json。只有需要落盘或使用身份时才补问缺项。首次先运行下列第一条预览目录和剩余容量，确认无误再执行第二条。用真实期号、拍摄日、城市及主题替换示例。

```sh
python3 -B "<skill>/scripts/episode.py" config.local.json EP01_2026-01-01_City_Topic
python3 -B "<skill>/scripts/episode.py" config.local.json EP01_2026-01-01_City_Topic --create
```

```text
project_root/
  config.local.json                    本地私有，建议放这里
  episodes/<期号_拍摄日_城市_主题>/
    episode.md                         自动生成的八章底稿
    plan.json 与 edit/v1/              分镜、EDL、提词稿
    render_final.py、timeline.json     当期脚本和实用时间线
    thumbnails/、thumb_final.jpg       封面候选与定稿
    subtitles_EN.srt、publish_meta.md  英文字幕与发布资料

disk_root/
  YT_Active/<同一期名>/
    raw/                               相机原片
    audio/                             vo_full.wav 或 vo_full.m4a
    tmp/                               抽帧、识别和渲染缓存
    output/                            粗剪、审片、成片和字幕
  YT_Finals/<发布年份>/<期名>/          归档时建立年份和期名子目录
  YT_Broll_Bank/                       精选可复用空镜
```

后续命令里的 raw、tmp、output 指脚本返回的硬盘绝对路径。edit 指当期轻量目录。plan.json 里的 source_dir 指原片，跨盘时可用绝对路径。设置 TMPDIR、TEMP、TMP 和所用工具的缓存路径到本期 tmp。硬盘未挂载、路径不明确或空间不足时停止大文件操作，继续文稿工作。重复 --create 不覆盖已存在的底稿。新旧工程分开，禁止跨期复用禁用表、录音切点或人物资料。
