# 工具路由 · 把对的工具放到对的工序

生成模型、3D、NLE、程序化图形都是可替换的执行器。稳定主链是 **创意简报 → 镜头 IR → 素材/资产 → 确定性时间线 → 混音/QA**。先 `doctor` 看本机实际能力，再路由；缺一项不阻断全片，但不能把没跑过的后端写成已生成。

## 1. 本机探测与优先级

| 能力 | `capabilities.json` 键 | 适合 | 在本技能中的状态 |
|---|---|---|---|
| FFmpeg/ffprobe | `tools.ffmpeg/ffprobe` | 归一化、剪接、调色、响度、封装、图片推拉编码 | 核心，已端到端验证 |
| Pillow/NumPy/OpenCV/SciPy | `resources.python_modules` | 原创运动图形、字体排版、素材筛选、QA 联系表、原创合成音频 | 核心；缺 Pillow/NumPy 不能渲染，先安装 `requirements.txt` |
| Blender | `tools.blender` | 原创反射雕塑/抽象产品、可控镜头、摄影机轨迹、授权 3D 车型 | `handoff --target blender --execute` 调用 `scripts/blender_motion.py` 渲 PNG；没有 Blender 时只保留可执行脚本 |
| DaVinci Resolve | `tools.davinci_resolve` | 继续套 LUT/节点调色、Fusion、细剪、交付母版 | 检测应用/内置 ResolvePython；可出 FCPXML/EDL，`handoff --target resolve --execute` 尝试建图锁时间线 |
| Premiere Pro / Final Cut / 剪映 | 不在自动探测写死 | 用户已有项目、模板、字幕、手修 | 出 FCPXML/EDL 与逐镜中间片；剪映通常导入 EDL/逐镜 MP4，需以本机版本实测 |
| Remotion | `tools.remotion` | React/CSS 驱动的精确排版、图表、数据可视化、复杂 MG | 未打包依赖；已有项目/CLI 时按该项目自己的 composition 规范制作，再作为 `video` 镜头接回 |
| ComfyUI | `resources.comfyui_url` | 本机节点式生成图片/视频/音频，工作流可复现 | 只探测 `COMFYUI_URL`；需按已安装工作流执行，不上传私有素材到远程未知地址 |
| 云端生成/ASR | `resources.generation_api_configured` | 生成 B-roll、图生视频、数字人、转写、拟音 | 只报告变量是否设置；实际调用须使用当前环境已有连接器/SDK、用户授权与预算 |

`doctor` 永不打印密钥值。外部命令通过 argv 数组调用，用户路径作为独立参数；不要拼成 shell 字符串。

## 2. 选路规则

1. **已有真实素材优先**：真实产品/人物/车型比通用生成更可信。分析清晰度、曝光、运动、亮斑、时长，选高光窗口；人物/车型语义仍需看图或 VLM 标注，文件名标签不可靠。
2. **缺什么补什么**：缺氛围空镜才考虑生成；缺精确文字/数字/Logo 走程序化/3D；缺节拍/情绪底色先找授权音乐或原创合成；高清主片不缺时不要花生成预算重做。
3. **写实产品先锁资产**：参考图/车型三视图/材质色/主光方向先定；轮毂数、格栅、徽标、比例是 QC 点。没有授权模型或真实素材时，交付原创概念片/分镜与提示词，不冒充车型广告。
4. **成本从小到大**：静帧/关键帧 → 低分辨率 3 秒样 → 全量单镜生成 → 剪辑层只取有效段。付费前把 provider、单价估算、镜头数、分辨率、时长、是否上传用户素材写入计划；用户明确授权才执行。
5. **统一镜头 IR**：不论来自相机、Blender、Remotion 还是生成后端，回到时间线都作为 `source.type=video/image/ai_video/blender`、统一尺寸/帧率/时长、统一声景与字幕规范。
6. **预览再全量**：视觉分歧大时先渲 3 秒 style proof（同一标题/主体动作/一个转场/一个 hit）。选定后全量；不要为了省一步渲染让用户等十分钟才发现方向不对。

## 3. 生成式视频的镜头规格与提示词

### 3.1 单镜最小块

```yaml
shot_id: S07
timeline: {start: 8.44, end: 9.38, fps: 30, purpose: "从材质蓄能切到全车姿态"}
framing: {shot: low three-quarter hero, angle: low, lens_mm: 50, dof: shallow}
subject: "同一辆银色双门轿跑；轮毂、灯带、车漆引用 car_ref_v3"
action_beats:
  - {at: 0.18, event: "日行灯由内向外依次点亮"}
  - {at: 0.58, event: "前轮轻转，车身微沉"}
camera: {move: slow orbit right, speed: low, stability: gimbal}
lighting: "左后方日落侧逆光勾边；巨大暖白柔光面扫过门板；湿地面弱反光"
palette: [obsidian_navy, mercury_silver, sodium_amber]
texture: "真实金属反射、细颗粒、克制高光晕染，无塑料感"
sound: {ambience: "远处城市低频", foley: "灯组继电器轻响", music: "低频蓄能"}
continuity: {product_ref: car_ref_v3, prev_last_frame: S06_out.jpg, seed: 4812}
negative: "extra logos, warped spokes, flicker, unreadable text, body deformation"
```

依据：OpenAI Sora 提示指南建议一个镜头块一个机位/主体动作/灯光配方；Runway 图生视频把图像作为构图/风格锚、文本主要描述运动；Kling 官方列多关键帧与参考职责；这些是提高可控性的实践，不保证每次服从。

### 3.2 可复用文字骨架

```text
[用途] 为{人群}制作{时长}{画幅}{风格}短片的一镜；本镜承担{叙事目的}，位于总片{t0–t1}。
[画面] {景别+机位+焦段+景深}。{主体及必须保持的识别特征}。{环境、时间、天气、材质}。
[时间] 0.0–{ta}: {一个明确动作/达到姿态}；{ta}–{tb}: {停顿/第二微动作}。
[相机] {一个运动+方向+速度+稳定方式}；不要额外切镜。
[光色] 主光{方向/软硬/色温}；辅光/轮廓光{...}；反射{...}；色彩锚点{3–5个具体色}；质感{...}。
[声音] 台词/环境/拟音/音乐角色各自分开；没有把握的台词不要生成。
[连续] 沿用{ref id}；衔接{上镜末帧}；结束停在{便于下镜接续的状态}。
[排除] 额外品牌/水印/错误文字/多余运动/风格漂移/结构变形。
```

动作越具体越可拍：把“车很酷地出现”改为“0–0.35 秒车轮从左后方入画，0.35–0.75 秒车身滑过，0.75 秒尾灯离开画面，相机低位固定、轻微向右跟摇”。不要同时要求环绕、变焦、雨、烟、开灯、多人动作与一句长台词。

### 3.3 迭代与重试

1. 先轻提示得到可用构图，再一次只改一个变量（焦距、光位、色彩锚、动作幅度中的一个）。
2. 出现意外切镜时删除“切到/蒙太奇”等表达，强调 single continuous shot，提高时长或简化动作。
3. 参考图锁身份，尾帧续拍锁连续性；跨镜只做少量可区分动作，不要每镜都 360° 变形。
4. 每镜最多 3 次自动重试，记录每次 seed、prompt diff、耗时、费用、拒绝原因；之后换参考帧/缩近景/改程序化/用已有素材避让。
5. 成功镜头只留有效段；字幕、Logo、UI、精确数字交给后期，不让扩散模型生成后祈祷它拼对。

## 4. 生成后端地图（2026-12 调研快照）

星标与更新日期会变，不把星标当画质或安全排名。代码许可、模型权重许可、服务条款、训练数据/输出商用权是不同层。

| 后端 | 能力与适用 | 许可/部署注意 |
|---|---|---|
| [LTX-2 / Lightricks](https://github.com/Lightricks/LTX-2) | 官方定位同步音视频基础模型；支持多镜头/蒸馏/DFR 管线，适合评估带声音的高配生成 | 代码 Apache-2.0；权重另受 LTX-2.x Community License；示例模型巨大（数十 GiB 量级），CUDA/Linux 偏多 |
| [Wan2.2](https://github.com/Wan-Video/Wan2.2) | T2V/I2V/TI2V/Animate/S2V；5B TI2V 面向消费级 GPU，可经 ComfyUI/Diffusers | 仓库 Apache-2.0；具体权重版本与显卡要求逐模型卡核对 |
| [HunyuanVideo-1.5](https://github.com/Tencent-Hunyuan/HunyuanVideo-1.5) | 较轻量 8.3B T2V/I2V，带 Prompt Handbook；适合本机/私有 GPU 评估 | 腾讯自定义许可，GitHub 元数据可能 NOASSERTION；地区/规模/商用条件以原文为准 |
| [HunyuanVideo-Foley](https://github.com/Tencent-Hunyuan/HunyuanVideo-Foley) | 视频+文本条件同步拟音/环境声，官方称 48kHz | 自定义许可；适合给静默镜头补拟音，对白/音乐仍独立混音 |
| [FramePack](https://github.com/lllyasviel/FramePack) | 低显存做较长图生视频/动态参考 | Apache-2.0；TeaCache/量化改变结果，适合长镜头候选而非精确产品证据 |
| [ComfyUI](https://github.com/Comfy-Org/ComfyUI) | 通用节点宿主/API，可跑上述多种模型 | GPL-3.0；节点包、模型权重各有许可；本机运行优先保护私有素材 |
| [Open-Sora](https://github.com/hpcaitech/Open-Sora) / [CogVideo](https://github.com/zai-org/CogVideo) | 研究/复现与旧硬件备选 | 仓库 Apache-2.0；先检查论文/权重条款与维护活跃度 |
| [ViMax](https://github.com/HKUDS/ViMax) | 剧本/分镜→角色引用和关键帧→并行渲染；也有本地 Code-to-Video | MIT；外部模型 API 另计费，安装平台有限，本技能只借鉴统一 IR/编排 |
| [OpenChatCut](https://github.com/0xsline/OpenChatCut) | 本地优先多轨时间线、Agent/MCP、字幕/关键帧/LUT/FCPXML | AGPL-3.0；如作为后端或修改分发要核对义务，Pro 商业边界另看 |
| [MoneyPrinterTurbo](https://github.com/harry0703/MoneyPrinterTurbo) | 主题→脚本→素材→TTS→字幕→BGM 批量工程 | MIT；模板化/素材同质化风险，由本技能接管导演层与审片 |
| [FunClip](https://github.com/modelscope/FunClip) | 中文 ASR、时间戳、标点、热词、说话人、多段裁剪 | MIT；模型权重另看；适合访谈/直播/知识口播初剪 |
| [AutoCut](https://github.com/mli/autocut) | 字幕驱动，保留/删除句子再裁剪合并；支持 faster-whisper/MLX | Apache-2.0；是文本剪辑器，不承担审美判断 |
| [Whisper](https://github.com/openai/whisper) / [faster-whisper](https://github.com/SYSTRAN/faster-whisper) / [WhisperX](https://github.com/m-bain/whisperX) | 多语种转写、高吞吐、词级对齐/说话人 | MIT/MIT/BSD-2；专名与数字需人工校对，字卡不能直接等同逐字字幕 |

调用闭源模型时使用当前会话已有的官方连接器/SDK与其最新能力，不在 skill 里硬编码可能过期的模型 ID、额度或价格。没有 key/GPU 时，把后端写入 `resource_plan.json` 为 `not_configured`，继续离线概念片或用户素材方案。

## 5. Blender 适配器

内置 `scripts/blender_motion.py` 是 Blender 3.6+ 的标准 bpy 脚本，无插件依赖：

- 根据 timeline 的 dark/mid/bright/energy 生成反射铬、枪灰、能量发光、黑玻璃材质；
- 创建主液态环、轨道发光线、内核、内环，慢速差动旋转；
- 大型柔光面主光、能量条轮廓、冷色补光、顶部勾边、环绕相机；
- 按目标竖横尺寸、fps、时长输出 `frame_0001.png…` 与 `aesthetic_hero.blend`、`blender_render_manifest.json`。

执行：

```bash
python3 <skill-dir>/scripts/director.py handoff --project <项目> --target blender --execute
```

或 `handoff/blender/RUN_BLENDER.sh`。无 Blender 时命令只生成脚本与 runbook。输出后把 PNG 序列编码为与目标同规格的 H.264 中间片（ffmpeg `-framerate fps -i frame_%04d.png -c:v libx264 -pix_fmt yuv420p`），再由 Agent 写入 timeline 某镜 `source={type:"blender",path:"...mid.mp4"}` 并重渲染/质检。**当前自动 planner 不会在你没要求 3D 时抢占素材位**；它是可选高质感插入镜头。默认雕塑是原创抽象艺术，不是具体车型；车型需加载有授权的 `.blend/.glb` 并检查轮毂、比例、品牌与商用许可。

Blender 对真实感的关键是反射塑形：大面积柔光形成连续漆面高光，清除杂物反射；小点光只做局部闪烁。纯 3D 材质/光照不自然比分辨率更常毁掉高级感。

## 6. Remotion / MG / 动态排版

Remotion 适合 React/CSS/SVG 代码控制的图表、数据可视化、复杂排版与交互转场。已有项目/CLI 时：

1. 读取该工程自己的入口、composition 清单与项目规范；
2. 用 `timeline.json` 的 canvas/fps/duration/typography/palette 做成 composition 属性；
3. 只渲需要的独立图形镜头或 alpha/绿底叠层，码率足够、帧率一致；
4. 回到 `timeline.json` 作为 `source.type=video`，由总装统一调色/混音/QA。

没有 Remotion 或 Node 项目时不用为一条片临时安装庞大依赖：内置 `type_burst/swiss_grid/gauge/black_gold_lines/paper_ink` 已可做原创字卡/仪表/网格/墨晕。它们输出的是完整镜头而不是透明叠层；复杂真实产品 UI/交互演示应优先现有 Remotion 工程或用户录屏。

## 7. 已有 NLE 的交接

| 目标 | 命令 | 实际交付 | 限制/验证 |
|---|---|---|---|
| FCPXML | `handoff --target fcpxml` | `handoff/timeline.fcpxml`，每镜引用 `work/shots/Sxx.mp4` | FCPXML 1.10；适合 Resolve/Final Cut/Premiere 的可编辑图锁导入，具体版本支持需目标 NLE 实测 |
| EDL | `handoff --target edl` | CMX3600 `timeline.edl` | 兼容面广，只有切点与 clip name；标题/调色已烘在中间片，音频为独立母带 |
| Resolve API | `--target resolve --execute` | 在运行中的 Resolve 建新项目/媒体池/时间线并追加每镜 | 需要应用运行且在 Preferences 允许 Local scripting；脚本只建图锁，不自动套用节点/调色，主音频 `work/mastered.wav` 单独导入 |
| Blender | `--target blender --execute` | 原创 3D 素材 PNG 序列与场景源文件 | 不是完整 NLE 时间线；需编码后插入 timeline |

内置 `fcpxml`/`edl` 已可生成；Resolve 脚本使用官方 `DaVinciResolveScript`、`CreateProject`、`ImportMedia`（新后台版返回空时回退 `MediaStorage.AddItemListToMediaPool`）、`CreateEmptyTimeline`、`AppendToTimeline`。本机已用后台 `-nogui` 实测创建 20 镜、450 帧图锁时间线并清理测试项目；若用户机器的 API 返回不可用，读日志，不谎称已打开工程；可先让用户允许 external scripting 或手动导入 FCPXML。剪辑软件的对外脚本通常只操作画面图锁，真正 native 调色节点/Fusion 标题需用户模板或进一步 GUI 操作，自动交接应明确这一层。

## 8. 素材与资源匹配

按镜头目的搜，不按“找一些高级素材”搜：

- **建立/英雄**：完整产品、空间关系、最强轮廓，优先用户自有或明确品牌资产。
- **细节/证据**：轮毂、灯、材质、手、界面；真实性能和功能必须有真实证据，不用生成图冒充参数证明。
- **呼吸/转场**：天空、路面反光、风、烟、纱布、抽象光；可用 CC0/授权库或原创程序化。
- **声音**：音乐从目标平台商用曲库/用户授权/原创合成选；Foley 可用授权库或合成，核查每个文件许可。

已知资源：

- **Poly Haven**（polyhaven.com）：HDRI、贴图、模型统一 CC0，适合 Blender 环境和材质；仍需检查“具体车型/商标”额外权利。
- **Freesound**：逐条许可，有 CC0、署名、非商业等；不能整站当成免版权。保存作者、URL、许可证与是否改动。
- **Rigacar** 等开源车型：GPL-3.0 等代码/资产条款与分发义务复杂，只记录链接不等于可自由商用/改标；优先官方授权或自制模型。
- **品牌/影视/音乐/字体**：广告音乐库、YouTube Audio Library 等许可按平台/用途有限定；不把某平台许可外推到站外电视广告。
- **字体**：随包 Bebas Neue、Space Grotesk、Cormorant Garamond、Noto Sans SC、Noto Serif SC 为 SIL OFL，许可文本在 `assets/fonts/OFL-*.txt`。SIL OFL 允许商用/嵌入，再分发字体文件需保留许可与版权，修改后遵守保留名等条款；不要用未授权商业字体。

每个外部资产在 `licenses.json` 或交付 `CREDITS_AND_LICENSES.md` 记录：名称、作者/品牌、URL、许可/购买凭证、用途地域/期限、是否修改、下载/使用日期。

## 9. 隐私、真实性与失败回退

- 本地优先：程序化图形、原创配乐、本地 FFmpeg/Pillow/OpenCV、Blender、Remotion、Resolve 不把用户素材发云端。
- 云端生成前确认：是否允许上传、数据保留/训练条款、地区、成本上限、失败计费、内容审核、AIGC 标识。未授权就不上传。
- 真人肖像/声音克隆、新闻/证言、产品功效、销量/评价、金融/医疗等高风险表述必须真实授权/证据；视觉漂亮不抵消虚假。
- 生成后端不可用：保留镜头规格/提示词/参考帧索引，先用程序化概念、用户素材或字卡完成可播版本，在 `resource_plan.json` 与交付说明写“生成镜头待补”。
- 调度失败：记录命令/退出码/最后错误到项目日志；同类外部错误不无限重试。核心工具缺失给一条清晰安装建议，不静默降级画质后仍称“高端成片”。
