<p align="center">
  <img src="assets/icon.svg" width="112" height="112" alt="KineLoom icon">
</p>

<h1 align="center">KineLoom</h1>

<p align="center"><strong>把节奏、主体与光，织成一支片子。</strong><br>
The <strong>Agent Skill</strong> for beat-synced, subject-aware AI video directing.</p>

<p align="center">
  <img alt="Python 3.9+" src="https://img.shields.io/badge/Python-3.9%2B-111827?style=flat-square&logo=python&logoColor=white">
  <img alt="FFmpeg" src="https://img.shields.io/badge/FFmpeg-9.x-15803D?style=flat-square&logo=ffmpeg&logoColor=white">
  <img alt="Agent Skill" src="https://img.shields.io/badge/Agent-Skill-2563EB?style=flat-square">
  <img alt="AI Video Director Skill" src="https://img.shields.io/badge/AI-Video%20Director%20Skill-7C3AED?style=flat-square">
  <img alt="Tests" src="https://img.shields.io/badge/tests-21%20passing-0F766E?style=flat-square">
  <img alt="License of bundled fonts" src="https://img.shields.io/badge/fonts-SIL%20OFL-9A3412?style=flat-square">
</p>

**KineLoom is an Agent Skill for AI video directing and automated editing.** 它是一个可以直接安装到 AI Agent 中的**视频导演 Skill／AI 视频剪辑技能**：入口是标准的 `SKILL.md`，调用名是 `$kineloom`，并自带完整 Python 渲染引擎、创意访谈界面、参考规范、素材工具与自动测试。

它不是把素材机械拼接，而是先把模糊的“我想要一条好看、有感觉的视频”拆成六个创作决定，再依次完成风格定调、镜头编排、素材语义审阅、主体感知重构、真实音乐跟拍、动效生成、混音、审片与交付。

名字来自 **Kine**（cinema / kinetic，电影与运动）和 **Loom**（织机）：节奏是经线，主体、色彩、字体、光线与声音是纬线，KineLoom 把它们织成同一支片子。

### 为什么它是一个 Skill

- **标准化入口**：根目录的 [`SKILL.md`](SKILL.md) 包含技能名称、触发场景、完整导演流程、工具路由和质量门槛；Agent 加载后按同一套方法工作。
- **可安装、可调用**：`install_skill.sh` 会把仓库链接到 Agent 的 skills 目录，用户可直接说“用 `$kineloom` 给我做一条 30 秒拍车短片”。
- **不只是提示词**：Skill 内含可执行的 12 风格配方、动效曲线、Beat Tracker、主体轨迹、渲染器、混音器、QA 与交付工具。
- **面向多种支持 `SKILL.md` 的 Agent runtime**：当前安装脚本默认链接到 Codex skills 目录；其它 runtime 可将整个仓库放入自己的 skills 目录。

搜索关键词：**AI Video Director Skill、Video Editing Agent Skill、AI 视频剪辑 Skill、Automated Video Editing Skill、Motion Design Skill、Creative Coding Agent Skill**。

## 它具体能做出什么

### 1. 六个问题，定下一支片子的呼吸

Agent 会先问清楚：**片长、竖/横画幅、风格、色彩取向、面向人群、主要剪辑手法**。每项都给真正不同的选择与取舍；用户已经明确的答案不会重复询问。

内置 **12 套完整风格 × 10 套色板 × 8 类受众模型 × 8 种剪辑语法**：

- 暗夜霓虹速度片、冷冽金属汽车编辑、落日公路、胶片私语、梦核柔光、东方水墨留白。
- 瑞士动能排版、Y2K 液态金属、极简科技发布、粗野拼贴、黑金静奢、运动脉冲高能卡点。
- 每套都定义视觉母题、材质与光、字体、运动性格、声音、适合人群与雷区，不是给同一模板换滤镜。

### 2. 有性格的动效，而不是会动的壁纸

- 显式运动曲线：烘焙式 cubic-bezier、阻尼弹簧、克制的过冲、错峰、退出加速。
- 主标题逐行自下而上遮罩揭示，最后一行使用重音色，主字落稳后强调线才绘制；落定后的版式保持稳定。
- 场景相机推近、拉远、横移、轻环绕与惯性落位只作用于画面，标题和读数独立于相机。
- 光轨分为远、中、近三层景深；液态铬使用程序化摄影棚反射、硬条灯高光与暗负反射；仪表、网格、水墨、胶片与金色曲线各有不同运动语法。
- 新增五个独立视觉家族：**雨窗折射**、**丝绸极光**、**棱镜色散**、**动态等高线**、**静奢弧光**。12 套风格现在从 18 类程序化场景按语义编排，而不是所有风格轮流套同一批模板。
- 全画面闪白、甩镜、切片是稀缺重音：长片最多 3 次，短片最多 1 次，且只出现在真正的升级或高潮。

### 3. 真正听懂音乐的 Beat Tracker

输入自己的音乐时，KineLoom 会直接分析音轨：

- STFT 对数谱通量提取全频、低频与高频 onset。
- 自相关 tempogram 估计真实速度，处理半速/倍速歧义；速度置信度与相位置信度分开报告。
- 动态规划先找到周期脉冲，再在半个周期内搜索低频鼓/贝斯能量最大的相位，把网格拉回正拍，避免响亮的反拍踩镲抢走拍点。
- 强拍判断使用实际 35–180 Hz 攻击能量和低频谱通量，不把全频亮度算进去；若各拍相位差异不足，`downbeat_confidence` 降低并明确警告，不再把速度的 0.99 当成相位/强拍也很确定。
- 镜头切点落在实测拍点上；拍点脉冲驱动光轨长度、仪表辉光、铬面高光与强调线。
- 静音、白噪声或无法可靠跟踪的音频会低置信回退并给出警告。

```bash
python3 scripts/director.py beats --audio song.mp3 --duration 30 --output beats.json
```

### 4. 看懂素材语义，跟着主体重构画幅

上传自己的图片/视频后，`review` 会生成语义审阅图与自动主体框。Agent 或用户在看图后填写 `semantic_annotations.json`：主体是什么、场景、动作、情绪、景别、英雄程度、适合在 hook / detail / climax / payoff 哪里出现。

- 自动分析结合谱残差显著性、局部 Lab 色彩对比、清晰度、运动显著性、人脸检测与时间连续性。
- 视频主体不是只取高亮下半部：运动前景会先做时空边缘桥接并取连通体，再与明亮核心求并集，把同速运动的暗色车顶、车窗或上半身补回主体框。
- 自动线索不会冒充物体识别；真实车型、人物、材质与动作由能看图的 Agent/用户审阅确认。
- 选材按镜头角色与语义匹配，不再只按清晰度轮询；同一素材过度复用会被惩罚。
- 静帧在 `focus` 主体锚点上做推拉与横移；视频沿 `subject_track` 插值移动主体，平滑后按目标竖屏/横屏实时求裁切窗口。
- 主体偏右、偏左或从画面一端移动到另一端时，重构画面会跟随主体，而不是中心硬裁。

```bash
python3 scripts/director.py review --project ./my-film
# 查看 semantic_review/asset_*.jpg，填写 semantic_annotations.json
python3 scripts/director.py plan --project ./my-film
```

**能力边界：** 仓库不捆绑 YOLO、SAM、CLIP 或云端视觉模型权重。自动模块回答“哪里在运动/哪里最显眼”以及给出完整主体候选框；它不会可靠回答“哪辆车是主角、人物在做什么、哪句话最精彩”。这些真实语义来自能看图的 Agent/用户写入的 `semantic_annotations.json`，或由用户接入自己的视觉后端。

#### 长视频扫描：从一小时原片筛到可审阅场景

`scan` 用 160px 低分辨率、4 fps 的流式探测扫描长视频，不需要把整部片子加载进内存：

- 自适应 HSV 直方图/像素跳变做场景硬切检测，并设置最短场景时长。
- 每个场景计算运动均值/峰值/P95、清晰度、亮度、饱和度与可选音轨 RMS 能量，定位动作峰值时间。
- 按运动、清晰度、响度、色彩和语义英雄分为场景排序，围绕动作峰值切出指定数量的候选片段，输出 `longform_report.json` 与可直接交给 `plan` 的 `highlight_manifest.json`。
- 为排名靠前的候选生成 `longform_review/` 三帧审阅条（开始 / 动作峰值 / 结束），Agent 或用户据此判断人物、动作、对白与故事价值。
- 可附 `longform_annotations.json` 给场景补 `hero_score / role_tags / subjects / action / dialogue_summary`；可附 SRT 字幕把对白文本对齐到场景。
- 这一步是客观高光候选筛选，不是剧情理解。没有字幕/语义标注时不会声称听懂了对话或故事。

```bash
python3 scripts/director.py scan \
  --video raw_footage.mp4 \
  --output ./my-film/longform_report.json \
  --target-duration 30 --clip-length 3.0 \
  --annotations ./my-film/longform_annotations.json \
  --transcript ./my-film/dialogue.srt

# highlight_manifest.json 放入项目目录后，plan 会自动合并高光候选
python3 scripts/director.py plan --project ./my-film
```

### 5. 有克制的色彩、材质与光学

每套色板显式定义 `ground / atmosphere / primary / accent / highlight / support`，不靠运行时猜哪块颜色代表什么。

- 霓虹用窄亮高光、少量暖色和辅助色光轨；暖胶片用细颗粒、轻微柔化与暖 halation；黑金与冷钢压低泛光；水墨保留纸白与留白；银盐只处理亮度层次。
- 全局后期采用阈值 bloom、halation、暗角与颗粒，不透支暗部，不让所有高光同样亮。
- 背景、主体与文字的光比和负空间经过构图安排；可读性不是最后加一圈粗描边。

### 6. 原创配乐、响度母带与审片闭环

- 没有授权音乐时，可按风格、BPM 与镜头角色合成原创鼓、贝斯、pad、pluck、riser、whoosh 与 impact；不使用第三方采样。
- 两遍 EBU R128 响度标准化，最终测量成片 LUFS 与真峰值。
- 自动 QA 检查精确帧数、视频流时长、分辨率、帧率、编码、像素格式、AAC、响度与真峰。
- 像素级审美护栏测量明暗跨度、高光溢出、暗部压黑、负空间和色彩角色覆盖。
- 报告切点到最近拍点的平均/最大毫秒偏差，让“卡点”可以被验证。
- 输出联系表、代表帧、技术 QA、导演审片模板、标题 SRT、封面与交付包。

## 快速开始

### 环境

- Python 3.9+
- FFmpeg / ffprobe
- Pillow、NumPy、OpenCV、SciPy

```bash
git clone https://github.com/mixsad/kineloom.git
cd kineloom

# 检查环境；缺 Python 依赖时自动创建隔离的 .venv
sh bootstrap.sh

# 安装为 Agent 技能（链接到 ~/.codex/skills/kineloom）
sh install_skill.sh
```

重开会话后，可以直接对 Agent 说：

> 用 `$kineloom` 给我做一条 30 秒拍车快剪，先问我六个问题。

也可以只说“帮我做一条有氛围感的抖音情绪短片，先问我风格”，技能会被自动选中。

### 手工运行完整管线

```bash
# 1. 六步访谈；没有图形界面时可直接编辑 creative_brief.json
python3 scripts/director.py intake --out ./my-film

# 2. 查看本机能力：FFmpeg、Blender、DaVinci Resolve、Remotion 等
python3 scripts/director.py doctor --project ./my-film

# 3. 有用户素材时生成语义审阅图与主体框
python3 scripts/director.py review --project ./my-film

# 4. 分析节拍、匹配素材、生成逐镜时间线
python3 scripts/director.py plan --project ./my-film

# 5. 渲染画面、声音与最终 MP4
python3 scripts/director.py render --project ./my-film

# 6. 技术与审美质检
python3 scripts/director.py qa --project ./my-film

# 7. 打包成片、封面、字幕、报告与许可说明
python3 scripts/director.py package --project ./my-film
```

## 一支片子如何流过 KineLoom

```mermaid
flowchart LR
    A[六步创意访谈] --> B[创作简报<br/>Creative Brief]
    B --> C[能力探测与资源路由]
    C --> D[素材审阅<br/>语义 + 主体轨迹]
    C --> E[Beat Tracker<br/>BPM + 拍点 + 能量]
    D --> F[语义选材与分镜]
    E --> F
    F --> G[风格 Token + 运动编排]
    G --> H[逐镜渲染 / 调色 / 原创配乐]
    H --> I[QA：技术 + 拍点 + 像素审美护栏]
    I -->|有硬伤：定向修复| G
    I --> J[Package：MP4 / 封面 / SRT / 报告]
    J --> K[FCPXML / EDL / Resolve / Blender 交接]
```

### 真实声音与画面共用同一张节拍图

```mermaid
flowchart TD
    M[输入音乐] --> S[FFmpeg 解码]
    S --> O[多频带谱通量 Onset]
    O --> T[Tempogram 速度估计]
    T --> P[动态规划逐拍跟踪]
    P --> D[强拍相位 + 逐拍能量]
    D --> C[镜头切点]
    D --> V[光轨 / 仪表 / 铬面 / 强调线脉冲]
    P --> Q[QA 毫秒级切点偏差]
```

### 主体如何被重构到新画幅

```mermaid
flowchart LR
    F[原始素材帧] --> S[自动主体提案]
    S --> R[语义审阅与修正]
    R --> B[focus / track 归一化框]
    B --> I[按源时间插值 + 低通]
    I --> C[目标画幅裁切窗口]
    C --> O[缩放 / 调色 / 字幕安全区]
```

## 工程结构

```text
kineloom/
├── SKILL.md                       # Agent 导演流程与质量门槛
├── README.md                      # 项目介绍与效果
├── agents/openai.yaml             # 技能显示名、入口提示
├── assets/
│   ├── creative-recipes.json      # 12 风格 / 10 色板 / 8 受众 / 8 剪辑语法 / 运动 token
│   ├── icon.svg                   # KineLoom 标识
│   ├── fonts/                     # 5 个 SIL OFL 字体及许可原文
│   └── intake-studio/             # 本地六步图形访谈室
├── references/
│   ├── style-atlas.md             # 风格与色彩图鉴
│   ├── editing-grammar.md         # 节奏、动效、字体、转场与声景
│   ├── qa-rubric.md               # 技术闸门与 100 分导演量表
│   ├── tool-router.md             # Blender / Remotion / NLE / 生成后端路由
│   └── evidence-and-methods.md    # 82 个一手来源的证据蒸馏
├── scripts/
│   ├── director.py                # 命令行入口
│   ├── intake_server.py           # 本地访谈服务
│   ├── blender_motion.py          # 原创 3D 雕塑适配器
│   └── aesthetic_engine/
│       ├── planner.py             # 节拍、角色、释放重音与镜头规划
│       ├── renderer.py            # 素材重构、镜头、母带与封装
│       ├── motion_generator.py    # 程序化动态设计与光学
│       ├── motion_tokens.py       # Bezier / Spring / Stagger
│       ├── audio_synth.py         # 原创合成配乐与声效
│       ├── beat_tracker.py        # BPM / 拍点 / 强拍 / 能量
│       ├── longform.py            # 长视频场景切分 / 运动峰值 / 高光候选
│       ├── subject_locator.py     # 自动主体框与运动轨迹
│       ├── media_analysis.py      # 素材指标、语义审阅与标注合并
│       ├── qa.py                  # 技术、节拍与审美像素护栏
│       └── exporter.py            # 交付包与可编辑工程交接
├── tests/test_engine.py           # 21 项自动回归
├── bootstrap.sh
├── install_skill.sh
└── requirements.txt
```

## 已经验证的效果

| 验收项 | 实测结果 |
|---|---|
| 自动回归 | **21 项通过**：风格/配色/运动规划、18 类程序化场景矩阵、标题入场、色彩角色、静音模式、暖调配乐、节拍跟踪与相位、偏位主体定位、运动框补全、长视频切分与高光、语义标注合并等 |
| 真实节拍跟踪 | 合成 128 BPM 音轨被检测为约 **127.8 BPM**，置信度 **0.94–0.96**，稳态拍点中位误差约 **8–9 ms** |
| 反拍踩镲专项 | **100 BPM** 低鼓在正拍、更响的高频踩镲在反拍：检测 **100.01 BPM**，自动纠正相位约 **+260 ms**，拍点中位误差约 **10.9 ms**；正拍相位与强拍相位均选对 |
| 节拍进入成片 | 提供真实音轨的 4 秒回归：5 镜、4 个切点，QA 测得平均/最大切点偏差均 **0 ms** |
| 主体定位 | 偏右暖色主体中心估计 **0.715**（真实约 0.72）；偏右静帧定位中心误差约 1.3 px |
| 移动主体重构 | 主体从横向画面的 x≈0.77 移向 x≈0.33，自动轨迹持续跟随；重构成 1080×1920 后，主体与轨迹保持在重构画框内 |
| 暗上半身补全 | 移动车辆只有下半部车灯高亮时，运动连通体把整车上半部分并入框：框高从约 0.16 恢复到约 0.29，中心回到主体中部 |
| 长视频扫描 | 多场景测试正确切出场景并排出快速运动高光；通过 `highlight_manifest.json` 接入 `plan` 后，多镜头会从不同高光窗口取素材而不是重复同一段 |
| 成片技术质量 | 1080×1920、30fps、15.000s、450/450 帧、H.264/yuv420p、AAC 48k，约 −14.3 LUFS、真峰约 −1.0 dBTP |
| 审美像素护栏 | 暗夜速度回归：强调色约 3%、高光溢出约 1.76%、负空间约 81%，无预警 |
| 可编辑交接 | FCPXML/EDL 可生成；DaVinci Resolve 21.2.1 后台 API 实测创建 20 镜、450 帧图锁时间线并清理测试项目 |

测试可复跑：

```bash
python3 -m unittest discover -s tests -p 'test_*.py' -v
```

## 设计边界

- **没有素材也能开始**：内置原创光轨、液态铬、仪表、胶片光学、水墨、网格与动态排版，可输出有设计的抽象概念片。
- **概念图形不是具体车型广告**：真实车型、人物、产品和功能证据优先用户实拍、授权模型或经过审阅的生成素材；程序化图形不会冒充真实产品实录。
- **语义是协作的**：自动主体提案解决“哪里最值得看”，Agent/用户审阅解决“它到底是什么、在做什么、为什么适合这个镜头”。
- **长视频高光不是剧情导演**：场景切分、运动/响度顶点击中候选区间；对白理解与故事价值需要字幕、转写或 Agent/用户对场景的语义审阅。
- **真实外拍分段变速不假装已完成**：程序化镜头的速度曲线是真实时间映射；外部实拍的复杂速度坡、光流补帧与非破坏性叠化可交 Resolve、Premiere、Final Cut 或 Remotion 完成，成片仍由 KineLoom 统一验收。
- **Blender 需要本机安装**：适配器与 bpy 场景脚本已包含；具体车型模型仍需用户提供授权资产。
- **不承诺“爆款”**：KineLoom 优化钩子、节奏、主体、可读性、原创性与声画品质，用证据与真实成片迭代，不把审美经验包装成流量保证。

## 字体与素材

随仓库分发的 Bebas Neue、Space Grotesk、Cormorant Garamond、Noto Sans SC、Noto Serif SC 均为 SIL Open Font License，许可原文位于 `assets/fonts/OFL-*.txt`。用户素材、音乐、车型模型与第三方生成内容的使用权由项目逐项记录；仓库本身不包含第三方影视、音乐、车型或生成模型权重。

---

<p align="center"><sub>KineLoom · Rhythm in. Frames out.</sub></p>
