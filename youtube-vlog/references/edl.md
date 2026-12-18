# 从素材到粗剪

以下示例在单期项目目录执行。把脚本路径替换为当前 Skill 的真实路径，用本机 Python 3.9+ 解释器。脚本参数可通过 `--help` 查询。无需指定操作系统。命令示例中的目录按当前项目替换。

## 1. 建立剪辑单

```sh
python3 -B "<skill>/scripts/vlog.py" scan "<raw>"
python3 -B "<skill>/scripts/vlog.py" check plan.json --source "<raw>" --probe --full
python3 -B "<skill>/scripts/vlog.py" build plan.json --source "<raw>" --probe --full --out edit/v1
```

- scan 需要 ffprobe，输出 JSON 清单。跳过隐藏文件。抽帧、听写、筛选和内容判断由执行者完成。
- 参考 [三种音轨示例](../assets/plan.example.json) 在项目中创建 plan.json。示例仅为 10 秒的格式测试片段，测试单镜或示例时省略 --full。完整工程使用 --full 校验八章、至少 600 秒、英语、无 BGM、横版 1080p 和帧率，偏离 11–14 分钟会提示。人工复核实际语言、出镜、禁用段和剪辑节奏。替换全部示例内容，按实际素材逐镜编写。不将示例当作真实用户经历。
- 旧工程可直接传已有 EDL，移动过的素材用 `--source` 指定真实素材根目录。相对路径从输入 JSON 所在目录解释。检查本期路径有效且落在用户提供的素材范围内。优先使用相对路径。若不同磁盘需要绝对路径，仅在本地工程保存。脚本忽略旧 source_path，以 source_dir 和 file 为准，遇到多根目录先统一索引。
- check 只读。没有媒体时去掉 --probe 可仅校验结构，不代表已核实源片。build 写到新目录，生成 edl.json、storyboard.md 和 vo_teleprompter.md；不覆盖同名文件。既有时间轴按 in/out 重算，成片实录时间线应独立保存。确认警告后再进入粗剪。无 VO 时提词文件为空。

## 2. 字段与约定

- 顶层 project、language、source_dir、target_resolution、target_fps、rules、shots。language 固定为 en，target_resolution 固定为 1920x1080，帧率可用 29.97 或 "30000/1001"。脚本仅为 en 估算英文词数和 WPM。分镜表的固定表头为英文，需要时按用户语言本地化。
- shots 按成片顺序排列。每镜用唯一 id，另有 chapter、file（素材根下相对路径，分隔符 /）、in、out（源片秒数，左闭右开）、audio_mode、ambient_db、visual、vo_or_dialogue、edit_note。把配音指示写入 edit_note，台词只放实际要说的内容。镜头计划时长等于 out 减 in。台词和现场原声分别用 VO、A-ROLL 两种模式，纯环境用 AMBIENT。不要把同一段有对白的原声当 VO 底噪。
- rules.safety_exclusions 用对象数组，每项含 file、in、out、reason。缺省 in 为 0，缺省或 null 的 out 到文件末尾，只写 file 即全禁。按完整主镜头、子镜头候选窗口检查。文字备注必须逐项复核，禁用范围转成结构化数组，其他降噪、遮罩、静音要求记入 edit_note 并在渲染前处理。不得通过清空规则来消除警告。
- visual_subcuts 中每段用 file、in、max_out、weight 和 visual。按正权重占比分配画面，声音仍取主镜头。若时长超过上限，在安全区内调权重或换素材，不延伸到禁区。没有子镜头时主镜直接供画面。chapter_card 用 title、subtitle。price_badge 用 text 和用于定位字幕的 trigger，旧版也可读 label 和 trigger_regex。
- 完成计划后复核总时长、各音轨时长、强转折与前段出镜时间。若一段素材需要额外屏蔽或静音，先制作脱敏副本并重新确认路径和时间码。

## 3. A 阶段粗剪

```sh
python3 -B "<skill>/scripts/preview.py" edit/v1/edl.json --tmp "<tmp>" --out "<output>/preview_rough_cut.mp4" --font "<本机支持目标文字的字体文件>"
```

需要 Python Pillow 10+、ffmpeg、ffprobe。优先复用本机环境。缺依赖时按当前环境用隔离环境或其他现有剪辑工具。默认 libx264，可用 --encoder 选择本机支持的 h264_videotoolbox、h264_nvenc 或 h264_qsv。大工程先用几个镜头试跑。只在指定 tmp 下创建本次独立缓存，结束时清掉本次生成的中间文件。

- 生成 H.264/AAC 带镜号、模式、主音源文件名和整段参考词的粗剪。按项目画幅等比加边，固定横版 1920×1080、30000/1001。VO 尚未叠加，仅压低底噪。A-ROLL 保留原声，AMBIENT 单放环境声。无音轨的非对白镜头暂用静音并说明。输出仅供审片、对词。
- 工具不解释自由文本指令，不自动处理画面遮罩、脏话、分句字幕、降噪、变速、复杂色彩管理或最终包装。遇到这些要求先做专用处理。对尚未解决的隐私或禁用项，跳过对应素材。遇到长文或不支持的字体时改用分页图层或合适字体。生成后抽查文字、快切和音画同步。
