# 证据与方法：KineLoom 的可执行依据

> 调研快照：2026-12-21。本文把一手规范、专业实践与创作研究压缩成能直接改变剪辑决策的规则，并在关键结论处保留原始来源链接。加载时机：导演定调、写分镜、调用 AI/3D、设置节奏或处理版权风险时。

证据标记：**【规范】**官方产品/平台规范或明确许可；**【专业】**一手专业实践、官方创作指南或同行评议；**【平台】**平台广告/营销样本与建议，不能外推自然流量因果；**【推断】**由上述证据推导的工程或审美规则，需用成片检验。GitHub 星数和模型版本会变化，接入前重新核对仓库与许可。

## 1. 导演的决策顺序

先把“好不好看”拆成可以判断因果的问题：观众为什么现在看、这一镜完成什么任务、切走时得到什么新信息或情绪。Adobe 对 Murch Rule of Six 的转述把优先级列为：情绪 → 故事 → 节奏 → 视线轨迹 → 二维构图 → 三维空间。【专业】这意味着一个漂亮但破坏情绪、说不清故事的转场应被删掉，而不是因为技术复杂而保留。[Adobe, Introduction to video editing](https://www.adobe.com/creativecloud/video/discover/edit-a-video.html)

把全片压缩成一句可复述的**创作命题**：主体 + 变化 + 情绪。例如“一辆电动轿跑把城市夜色变成速度脉冲”，胜过“高级、震撼、科技感”。首帧或前 1–2 秒给出可读的异常、欲望或未完成动作；中段每次升级须改变至少一项：信息、景别、速度、色彩、空间、声音或问题；峰值让最强画面、关键信息和声音落在同一短区间；结尾明确兑现开头承诺，再留 0.5–2 秒余韵或单一 CTA。【推断】平台指南也把前几秒的 hook 与后续 payoff 视为结构，而不是保证播放量的公式。[TikTok SMB Playbook 2025](https://ads.tiktok.com/business/library/TikTok_SMB_Creative_Playbook_2025.pdf)、[YouTube Shorts 入门](https://blog.youtube/creator-and-artist-stories/your-guide-to-getting-started-with-youtube-shorts/)

一个镜头最多承担一个主要任务：抓注意、建立世界、给证据、升级、释放或收束。镜头目的写不出来，通常说明它只是素材，不是剪辑。画面炫技必须服务一个主体动作；如果故障切片、粒子或镜头旋转让观众看不出主体，它就是噪声。【推断】

**审片按四个视角轮流看。** 第一遍静音只看画面，确认即使听不到音乐也能认出主体、看出景别变化、理解开头与结尾在说什么；第二遍闭眼只听声音，检查音乐结构、旁白清晰度、环境连续性和转场声是否与动作同向；第三遍正常播放，问自己哪一秒想划走、哪一镜重复、哪个峰值没有兑现；第四遍逐帧或慢放看字幕、轮辐、手部、漆面、遮罩边缘、闪白幅度与切点前后的两三帧。不要在第一遍就盯单个特效，否则容易用局部精致掩盖整体混乱。审片记录要写“时间码—看到的问题—它破坏了什么情绪或信息—下一次只改哪个变量”，这样才能形成可复用的导演判断，而不是每次凭模糊的“高级感”重做。修改优先顺序是删掉无功能镜头、补足关键证据、再调节奏、最后才加装饰；如果成片无需依赖某个模板也能成立，才算真正拥有了自己的结构。【推断】

## 2. AI 是摄影组，导演层是时间线

**最小生成单元。** 一个镜头块只写一个主体、一套灯光、一个清晰主体动作、一个相机运动和一个结果。Sora 2 官方提示指南建议按镜头组织，并用具体时刻写动作；Runway 图生视频指南指出构图和风格已由参考图决定，文本主要控制运动；Veo 的提示骨架可概括为摄影语言 + 主体 + 动作 + 情境 + 风格氛围。【专业】[Sora 2 Prompting Guide](https://developers.openai.com/cookbook/examples/sora/sora2_prompting_guide.md)、[Runway Image-to-Video](https://help.runwayml.com/hc/en-us/articles/48324313115155-Image-to-Video-Prompting-Guide)、[Veo 3.1 prompting guide](https://cloud.google.com/blog/products/ai-machine-learning/ultimate-prompting-guide-for-veo-3-1)

可落盘的镜头规格应包含：`purpose`（叙事职责）、`framing`（景别/机位/焦段/景深）、`subject`（外观锚点）、`action_beats`（如 0.20s 灯亮、1.10s 车轮转动）、`camera`（方向/速度/稳定方式）、`lighting`（主光方向/质量/色温、辅光/轮廓光）、`palette`（3–5 个色彩锚点）、`sound`（对白/环境/拟音/音乐留白）、`continuity`（角色/产品/场景参考、上镜末帧）、`negative`。【推断】官方指南中的强提示都强调具体照明、色彩和动作拍点，而不是堆抽象形容词。

**连续性靠资产。** 参考图锁外观，中间关键帧锁过程，首尾帧锁结果，上一镜末帧可作下一镜首帧。跨镜保持同一主光方向、色温逻辑和少量色彩锚点，比每镜换一种“电影感”更统一。可灵 4.0 官方手册列出最多 10 张首/尾/中关键帧、3–30 秒等能力；具体接口和额度会变，接入前重查。【专业】[Kling 4.0 使用手册](https://klingai.com/document-api/api/usage-guide/kling-4-0.md)、[Runway Image-to-Video](https://help.runwayml.com/hc/en-us/articles/48324313115155-Image-to-Video-Prompting-Guide)

**重试必须收敛。** 先轻提示建立可用结果，每次只改一个变量：相机、动作、灯光或色彩锚点之一。动作失败时先简化成一个主体动作加一个相机运动；画风接近但细节错时保留结果当参考。每镜自动重试最多 3 次，之后换 seed、换参考帧、裁近、改用已有素材或程序化运动图形；记录失败原因，禁止无限抽卡。【推断，依据官方迭代建议】[Sora 2 Prompting Guide](https://developers.openai.com/cookbook/examples/sora/sora2_prompting_guide.md)、[Runway Camera Terms](https://help.runwayml.com/hc/en-us/articles/47313504791059-Camera-Terms-Prompts-Examples)

**路由而非模型崇拜。** 精确 Logo、UI、字幕、价格和参数交给排版/合成/3D，不让扩散模型猜字；真实车型、人物证言和证据镜头优先用户实拍或授权资产；慢、低、近的材质与光影空镜适合图生视频；需要几何一致、可重复相机轨迹的镜头交给 Blender。生成模型只供镜头素材，节奏、转场、字幕、混音与验收由确定性时间线完成。【专业+推断】[Sora 2 Prompting Guide](https://developers.openai.com/cookbook/examples/sora/sora2_prompting_guide.md)、[Blender 命令行渲染](https://docs.blender.org/manual/en/latest/advanced/command_line/render.html)

截至调研日的开源候选：Wan2.2 适合本机/私有 GPU 的 T2V/I2V；HunyuanVideo-1.5 是较轻量候选并有提示手册；FramePack 面向低显存长镜头；LTX-2 系列探索同步音视频与多镜头；ComfyUI 是工作流宿主；OpenChatCut 提供 Agent/MCP 与可编辑多轨时间线；ViMax 展示“分镜→资产引用→并行渲染→总装”；FunClip、AutoCut、faster-whisper、WhisperX 可做中文/英文转写、字幕和语义选段。**代码许可不等于权重许可**：LTX-2 代码 Apache-2.0 但权重另有 Community License；Wan2.2、FramePack、AutoCut 为 Apache-2.0；HunyuanVideo 为自定义许可；ComfyUI 是 GPL-3.0；OpenChatCut、short-video-factory 是 AGPL-3.0；MoneyPrinterTurbo、FunClip、faster-whisper 为 MIT；Whisper 为 MIT；WhisperX 为 BSD-2-Clause。以接入当天仓库和模型卡为准。【规范】[LTX-2](https://github.com/Lightricks/LTX-2)、[Wan2.2](https://github.com/Wan-Video/Wan2.2)、[HunyuanVideo-1.5](https://github.com/Tencent-Hunyuan/HunyuanVideo-1.5)、[ComfyUI](https://github.com/Comfy-Org/ComfyUI)、[OpenChatCut](https://github.com/0xsline/OpenChatCut)、[ViMax](https://github.com/HKUDS/ViMax)、[MoneyPrinterTurbo](https://github.com/harry0703/MoneyPrinterTurbo)

## 3. 汽车影像：先塑光，再剪节奏

**反射就是车身造型。** ASC 摄影师 Bill Bennett 用巨大的柔光面在漆面上形成连续渐变高光，让肩线、弧面与体量可读；零碎小光点、摄影师/灯架倒影和杂乱环境反射会破坏造型。负反射（黑旗、暗环境）与亮面同样重要。自动质检要看高光是否保留渐变、暗部是否有结构、灯与轮毂高光是否被过曝吞掉。【专业】[ASC, Car Talk](https://theasc.com/post/shot-craft/car-talk/)、[ASC, Using Specular Reflections](https://theasc.com/article/shot-craft-using-specular-reflections/)

**机位和相对速度是叙事。** 保时捷导演 Jeff Zwart 建议先围车试低/高机位、广角/长焦；让车显得快要迎向车，让观众看清车要与车同速，制造紧迫可追车到几乎跟不上。造型镜靠慢推、小环绕、长焦、反光滑掠和稳定英雄定格；证据镜拍灯组、透镜、轮毂、内饰缝线、旋钮、踏板等机械/触感细节；运动镜用同速跟拍、迎车逼近、追车、遮挡、隧道灯带和扬尘，但每种运动只服务一种情绪。【专业】[Porsche, Filming cars with Jeff Zwart](https://newsroom.porsche.com/en_AU/2020/sport-lifestyle/porsche-masterclass-part-8-filming-cars-jeff-zwart-21039.html)

**动作峰值命中声音重音，不是鼓点驱动一切。** CapCut 官方建议忽略多数自动节拍标记，保留动作余量。如果接触发生在镜头第 0.4 秒，就让镜头提前 0.4 秒开始，使动作命中重音；一个镜头可跨多个鼓点。先原速粗剪并通看，再加入速度坡道和特效。【专业】[CapCut, Sync clips to the beat](https://www.capcut.com/resource/how-to-sync-music-to-video-beats-in-capcut)、[Adobe, Time remapping](https://helpx.adobe.com/premiere/desktop/edit-projects/change-clip-speed/change-clip-speed-and-duration-using-time-remapping.html)

**速度坡道是少量使用的高杠杆。** 五种起点：①吸入—落定：接近峰值加速，动作峰值降到约 0.35–0.5× 再回 1×；②冲刺切：最后数帧加速到运动模糊峰值硬切；③加速蓄能：0.8×→1.5×→3× 接 riser；④回旋镖：只用于无方向性的光带/材质，人物和车辆倒放通常穿帮；⑤轻量呼吸：1×→0.75×→1×。轮毂辐条、格栅、灯组、玻璃反射和快速遮挡最易出现插帧伪影；有伪影就缩短慢段、降低倍率或恢复原速，高帧率实拍优先于事后补帧。【推断+专业】[CapCut, Change video speed](https://www.capcut.com/resource/how-to-change-video-speed-0-5x-and-2x)、[Adobe, Time remapping](https://helpx.adobe.com/premiere/desktop/edit-projects/change-clip-speed/change-clip-speed-and-duration-using-time-remapping.html)

**转场选择器。** 运动方向、屏幕位置或轮廓能接上，优先硬切/匹配切；运动快但方向不一致，用同向甩镜或前景遮挡在峰值切换；外部到内部、光照突变，用同形亮区匹配并让声音先入/延续；空间变化需要解释，用推进、拉远、环绕或形态匹配；方向相反又无遮挡依据，硬切当重音，别强行叠化。全片以硬切为底，只给少数关键时刻速度坡、遮挡或声桥，重音才成立。【推断】[CapCut beat sync](https://www.capcut.com/resource/how-to-sync-music-to-video-beats-in-capcut)、[Adobe cuts in film](https://www.adobe.com/creativecloud/video/post-production/cuts-in-film.html)

**车声是五层而不是一堆 whoosh。** 奥斯卡声音设计师 Mark Mangini 把车戏拆成引擎、轮胎、风、whoosh、掠过多普勒、震动与异响，强调“变化与递进”。自动混音可设：音乐床、车辆视角/动力层、路噪风噪胎噪、转场 Foley、低频 impact/空气。内舱/近外景/远驶过有不同空间感；纯电不能伪造换挡或排气，燃油不能错配路面；每条切点都放同一种 whoosh 很快廉价。先铺音乐并标少量真重音，再铺连续车辆底噪，最后给关键动作加拟音与冲击，给主音乐留 headroom。【专业+推断】[Mark Mangini, Designing a Car Chase](https://www.markmangini.com/Mark_Mangini/Blog/Entries/2022/4/19_Designing_a_Car_Chase.html)

**AI/3D 的边界。** 真实车型优先用户照片/实拍/授权模型。图生视频对慢、低、近的漆面、轮毂、灯组光影更稳；让光、反射、背景运动，少让车体大幅变形。逐镜查轮辐数量与转向、灯形、车身比例、徽标、反射连续性。需要精确环绕或重复相机轨迹时用 Blender；Poly Haven 的 HDRI、贴图、模型是 CC0；Rigacar 为 GPL-3.0，使用前核对版本兼容与分发义务；Freesound 每个声音许可不同（CC0、署名、非商业等）。【规范+厂商建议】[Kling AI Car Video](https://kling.ai/topics/ai-car-video)、[Poly Haven License](https://polyhaven.com/license)、[Rigacar](https://github.com/digicreatures/rigacar)、[Freesound Licenses](https://www.freesound.org/help/faq/)

## 4. 节奏蓝本与密度控制

拍长 = `60/BPM` 秒，小节长 = `240/BPM` 秒。128 BPM：1 拍 0.46875s、1 小节 1.875s、8 小节正好 15s；120 BPM：1 拍 0.5s、1 小节 2s。八分音符约 0.234s，只适合光带/闪白/冲击等“事件”，不足以读清新镜头。**快剪的最小默认镜头单位用一拍，不把半拍当常规切点**；更多冲击来自 BPM、局部短切簇和动作，而不是全程频闪。【推断】[CapCut beat sync](https://www.capcut.com/resource/how-to-sync-music-to-video-beats-in-capcut)

以下密度是控制脚本的起始值，不是行业定律。切点密度按最终时间线上可见画面变化统计，不能靠重复同一帧虚增。

| 模式 | 正常单镜 | 平均密度 | 局部爆发 | 呼吸位 |
|---|---:|---:|---:|---|
| 液金奢华/感官 | 1.4–3.0s | 0.3–0.7 cut/s | 少量 0.7–1.0s | 重音后长稳造型，英雄尾 1.5–3.0s |
| 自然生活/品牌故事 | 1.0–2.5s | 0.4–1.0 cut/s | 0.5–0.8s 蒙太奇 | 动作完整，结尾有落点 |
| 混合性能快剪 | 0.6–1.2s | 0.8–1.6 cut/s | 0.23–0.55s/镜，2–4 cut/s | 爆发前留白，至少两个慢锚点，尾 ≥1s |
| 强势街头/Phonk | 0.4–0.9s | 1.1–2.2 cut/s | 3–5 cut/s 的短簇 | 每次大爆发后换景别/方向并停 0.8–1.5s |

【推断】依据 CapCut/Adobe 官方节奏建议与专业汽车影像案例综合。

**15 秒（128 BPM，8 小节）混合快剪。** 0–1.875s 冷开场钩子，最强细节或运动从第一帧出现，首镜至少约 0.8–1s 让标题可读；1.875–3.75s 只给方向/颜色/速度，不揭全貌；3.75–7.5s 首次给全车或完整主体，再接 4–7 个细节升级；7.5–11.25s 是 drop/高潮簇，短片之间穿插更稳锚点并改变景别/方向；11.25–15s 迅速变长、停止引入新信息，最后 1.2–2s 留在最强全貌、落版或记忆句。起点约 18–26 个信息镜头；奢华/感官改法只留 6–10 镜，靠反射、微距、内饰和英雄定格。【推断】

**30 秒（128 BPM，16 小节）四乐句。** ①0–7.5s 欲望与悬念：0–1s 钩子，5–7.5s 前完成第一次强揭示或提出问题；②7.5–15s 设计与工艺证明：3–5 个有信息增量的证据镜，中段可降速让观众读懂；③15–22.5s 运动与情绪升级：尺度、速度、声层逐层叠加，最高峰放在后半而非开头透支；④22.5–30s 释放与记忆：先延续一个大运动，再简化景别与声音，最后 2–3s 只放一个主落版/价值句/CTA。混合模式约 30–45 镜，奢华约 12–18 镜。【推断】

**45/60/90 秒。** 45s 在 9s 左右首次完整揭示，9–22.5s 每约 4.5s 换一个证明主题，22.5–33.75s 主高潮，之后 2–4 个长镜余韵，最后英雄画面至少 2s；60s 可做“召唤 0–15 / 雕塑与工艺 15–30 / 运动高潮 30–45 / 余韵与观点 45–60”四乐章，最后 2–3s 干净收束。90s 以上每 12–20s 换一层信息或能量，设置 mini-hook 与 mini-payoff，并用色彩、图形或声音母题桥接章节。【推断】

**情绪曲线优先于平均切速。** 混合快剪可用相对强度 `45→60→95(drop)→55→85→35→70→28`；奢华/感官用 `25→35→50→32→45→28`；强势街头以爆发簇组织 `70→85→55→100→45→95→30`。每次大落点后切换景别与运动方向，避免连续同向切让观众“滑过去没记住”。【推断】

## 5. 情绪审美：色彩、字体、运动与可访问性

**色彩不是决定论。** Jonauskaite 等 2020 的跨文化研究发现颜色—情绪关联有共性，也被语言与地理接近性调节；Elliot 与 Maier 2014 提醒该领域仍处早期。可用色板作为创作假设与一致性 token，不能声称“这个 HEX 必然让人停留”。先校正每镜曝光/白平衡，再风格化；肤色保留自然中间调与细节，背景可夸张、脸不能忽橙忽青。颜色分工比颜色数量重要：ground 大面积定底、light 建对比、accent 少而准、support 只过渡，单镜通常只用 2–3 个主角色。【专业+推断】[Jonauskaite et al. 2020](https://pubmed.ncbi.nlm.nih.gov/32900287/)、[Elliot & Maier 2014](https://pubmed.ncbi.nlm.nih.gov/23808916/)、[DaVinci Resolve Color](https://www.blackmagicdesign.com/cn/products/davinciresolve/color)

胶片感是独立可调层：grain 触感/记忆、halation 暖色高光溢出、bloom 扩散、chromatic aberration 只在边缘/冲击帧、vignette 收束、方向模糊匹配速度、VHS/日期戳只在明确旧媒介叙事中成体系使用。DaVinci Resolve 19 的 Film Look Creator 就把 halation、bloom、grain、flicker、gate weave、vignetting 分开控制；“电影感”不是一枚 LUT。【规范+推断】[Blackmagic Film Look Creator](https://www.blackmagicdesign.com/media/release/20240412-03)

**字体只设一个展示字族 + 一个信息字族。** 思源黑体/思源宋体、Noto CJK、得意黑、霞鹜文楷是 OFL 1.1 候选；展示字可以有个性，长段/对白用稳定黑体。1080×1920 的可读起点：情绪大标题 112–176px、信息标题 76–108px、对白字幕 56–68px 起、关键词 68–104px、微标签 36–44px；中老年或小屏对白可加大 20–30%。一屏一个焦点，字卡一般 4–12 个汉字；2–4 字关键词至少约 0.6–0.8s，常规 0.8–1.5s，重要标题 1.2–2.4s，长句不能压成 0.3s 闪字。【专业+推断】[Noto CJK](https://github.com/notofonts/noto-cjk)、[Source Han Sans](https://github.com/adobe-fonts/source-han-sans)、[Smiley Sans](https://github.com/atelier-anchor/smiley-sans)、[LXGW WenKai](https://github.com/Lxgw/LxgwWenKai)

**对白字幕与设计词卡分开。** Netflix 简体中文规范：一行最多 16 字、最多 2 行，成人阅读上限 9 字/秒、儿童 7 字/秒；避开脸、嘴、下方重要动作与已有屏幕文字，连续字幕不要上下跳。本技能更保守的成人目标为 7–8 字/秒、硬上限 9；词卡可以重排，但必须另交完整、可关闭/重排的 SRT/VTT。BBC 英文指南可作在线字幕行数/速度补充，中文项目优先采用中文规范。【规范】[Netflix Simplified Chinese Timed Text](https://partnerhelp.netflixstudios.com/hc/en-us/articles/215986007-Chinese-Simplified-Timed-Text-Style-Guide)、[BBC Subtitle Guidelines](https://www.bbc.co.uk/accessibility/forproducts/guides/subtitles/)

**对比按最坏背景帧。** WCAG 2.2 常规文字最低 4.5:1、大号 3:1，有意义图形 3:1；关键动态叠字建议争取 7:1 或用暗渐变 scrim/局部色块。细描边会抖，不能代替底托；要对文字出现、停住、退出各阶段取最亮背景和运动模糊帧检查。暖白压墨黑等组合天然高对比，朱砂等强调色作小字前必须另算。【规范+推断】[W3C Contrast Minimum](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html)、[W3C Non-text Contrast](https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html)

**运动 token。** 进入用减速曲线 `cubic-bezier(0.05,0.7,0.1,1)`，快进慢停；退出用加速曲线 `cubic-bezier(0.3,0,0.8,0.15)`，通常更短；形态/位置移动常用 `cubic-bezier(0.2,0,0,1)`。长过渡 450–1000ms、中 250–400ms、微反馈 50–200ms；情绪片可整体放慢到 400–700ms，燃剪标题可压到 100–200ms，但阅读停留另算。动画只做一个焦点；进入、停留和退出是三个不同约束。【规范】[Material 3 Easing & Duration](https://m3.material.io/styles/motion/easing-and-duration/tokens-specs)、[Apple HIG Motion](https://developer.apple.com/design/human-interface-guidelines/motion)

**舒适与安全。** WCAG 2.2 的三闪阈值可作保守基线：任何一秒不超过 3 次闪烁，且不做大面积红/黑白交替；默认不把频闪当高能。Apple HIG 也提醒无意义运动、持续振荡和大范围旋转会分散注意或造成不适。霓虹、故障、电子乐预设应能一键生成低刺激版：闪白改柔光渐亮、冲击帧不连续重复、降低震动/缩放、保持高对比字幕。【规范+推断】[W3C Three Flashes](https://www.w3.org/WAI/WCAG22/quickref/?versions=2.2#seizures_and_physical_reactions)、[Apple HIG Motion](https://developer.apple.com/design/human-interface-guidelines/motion)

## 6. 声景：让切点有重量

用三层先分工：**音乐**定情绪和结构 intro/build/drop/break/outro；**人声/旁白**传信息与亲密感，清晰优先；**环境/拟音**给触感、空间和因果。平台官方建议配音清楚、音量稳定、BGM 不压内容；声音与动作平行或放大，而不是从属于画面。旁白段减少高频配乐和切点 whoosh，不用 SFX 盖关键词。【规范+专业】[TikTok Creative Codes](https://www.tiktok.com/business/library/Creative_Codes_May_2023.pdf)、[抖音星图制作规范](https://www.xingtu.cn/help-center/facilitator/119192)

同步时：切点落在拍上，动作在强拍前 1–3 帧开始，让接触/方向改变命中重音；whoosh 峰值可略早于画面切换，impact 与落点同帧；大冲击后留短暂空隙让耳朵恢复。情绪款可用雨、风、翻纸、布料、冰块、脚步；高能款可用低频 pulse、金属 click、riser、进气/胎噪/whoosh，但必须有材质、方向与远近变化。Mangini 的方法与三层声景一致：先定声音美学，再分层设计变化与小大、少多、静响的递进。【专业+推断】[Mark Mangini](https://www.markmangini.com/Mark_Mangini/Blog/Entries/2022/4/19_Designing_a_Car_Chase.html)

## 7. 画幅、人群与留存

**竖屏 9:16** 填满屏幕，优先一个焦点、竖向线条、近景、前后景纵向叠层、由下向上或向前的运动。横素材要先分析主体轨迹再逐镜重构、扩图或背景延展，不能把居中裁切自动叫竖屏版。**横屏 16:9** 善用左右关系、环境、纵深与 wide→close→macro 的景别变奏；宽银幕遮幅后仍以最终平台 UI 检查字幕。【专业+推断】[YouTube Shorts 指南](https://blog.youtube/creator-and-artist-stories/your-guide-to-getting-started-with-youtube-shorts/)、[ASC The Art of the Ad](https://theasc.com/article/shot-craft-the-art-of-the-ad/)

**安全区是保守规划框，不是自然流量官方像素表。** 1080×1920 以 `x=120–888, y=288–1248` 作为跨平台关键文字/标志的保守起点，右下互动区附近把右界收窄到 `x≤780`；横屏预留四周约 6–10% 的环境边距。TikTok、抖音与剪映的具体 UI 会随版本、广告位与设备变化，没有一套可冒充所有自然流量场景的固定像素表；发布前必须用目标平台的广告预览、创作工具安全区与真机复查。人脸、眼睛、嘴、手势、标志和正在发生的动作永不被字幕或按钮盖住。【推断】[TikTok Creative Codes](https://www.tiktok.com/business/library/Creative_Codes_May_2023.pdf)、[抖音星图制作规范](https://www.xingtu.cn/help-center/facilitator/119192)

**人群是待验证假设。** 抖音官方八类商业人群（小镇青年、小镇中老年、Gen Z、精致妈妈、新锐白领、资深中产、都市蓝领、都市银发）是商业标签，不是审美定律；产品内优先用观看动机表达：三秒内要懂、审美/情绪共鸣、潮流文化、都市职场、亲子家庭、品质生活、银发便利、车迷/性能玩家、专业买家、无障碍/低刺激。每个选项决定语气、密度、字号、声音与证据，不决定刻板配色；例如银发不等于只给高饱和大字，而是清楚语音/停留/更高可读性；Z 世代也不能简化为满屏荧光。【规范+推断】[抖音电商新作者宝典](https://school.jinritemai.com/doudian/web/articlev0/aJNmGuahfT4d)、[TikTok Creative Codes](https://www.tiktok.com/business/library/Creative_Codes_May_2023.pdf)

**每 3–5 秒回答“为什么还看”。** 开头要让观众不读说明书就懂“这是什么/会发生什么/为何与我有关”；推进要出现一种变化而不是单纯多切；峰值把最强画面、声音和关键信息集中；结尾兑现开头问题；最后留 0.5–2s 沉降或首尾回环，CTA 短而单一。TikTok 官方也强调 hook 之后要有 payoff；但所有“前 1 秒/3 秒”窗口都是不同来源的实践建议，不是统一生理死线。【平台+推断】[TikTok SMB Playbook](https://ads.tiktok.com/business/library/TikTok_SMB_Creative_Playbook_2025.pdf)

**内部 Aesthetic Score（100 分，不是平台完播预测）。** 情绪与故事 20；节奏与剪辑 20；视觉语言与色彩 15；字体/版式/安全区 15；声音 10；原创与辨识度 10；包容/安全/权利 10。高分证据：一句能说清的情绪/观点、钩子—推进—兑现完整；镜头时长有长短对比且切点有动机；母题统一、肤色与曝光稳定；最坏帧能读完、对比达标；三层声景完整；至少一个专属视觉/听觉母题；有低刺激版与完整许可清单。任一硬门槛失败先修：侵权/误导、仿冒真人、未授权字体音乐、关键文字裁切/读不完、严重频闪、明显不同步、调速/AI 结构错误。90+ 只表示“可交付精品候选”，80–89 定向修，<80 回炉；最终仍以真实观看、留存与负反馈迭代。【推断】

## 8. 权利、真实性与交付边界

素材、音乐、字体、音效、模型/权重分别记账：名称、来源 URL、作者、许可证/授权范围、是否商用、是否改作、日期。优先级：用户自有/已授权 → 明确可商用 CC0/已购 → 逐项核对 CC-BY → 只做研究参考的链接；不可把爆款成片、影视片段、游戏拆包模型或品牌原片直接拼入成片。平台曲库许可通常限该平台，不能自动拿去站外商用；AI 生成声音/脸要有授权，不伪造证言、专家背书、销量、评价或倒计时。涉及真实产品性能、价格、功能与新闻时，生成镜头不得伪装成真实测试或实录；在工程中标记 `synthetic`，按投放地区/平台/客户规范决定显著标识。平台规范还禁止未授权第三方名称/Logo/形象/影视频片段、搬运、绝对化或虚假功效宣称；未成年人出镜/代言从严，必要时升级人工合规复核。具体法律判断由专业人员作出，本技能只做清单与风险升级。【规范】[抖音星图制作规范](https://www.xingtu.cn/help-center/facilitator/119192)、[YouTube Shorts 音乐资格](https://support.google.com/youtube/answer/13486873?hl=en)、[Freesound FAQ](https://www.freesound.org/help/faq/)

调研未发现可信且通行的所谓“SCARE 视频设计标准”；更可能是 style guide（风格指南）、design tokens（设计 token）、score/rubric（评分量表）或 schema（数据契约）的口误。本文件采用这四者可执行的组合：**VideoDesignSpec** 把六个访谈答案编译成画幅/节奏/色板角色/字体运动/声音 token；**timeline schema** 记录每镜目的、来源、动作、节拍与许可；**QA rubric** 做客观+人工验收；**style guide** 约束一致性与低刺激降级。不得虚构一个“SCARE 官方标准”。【推断】

## 9. 可执行细则

**把文字提示写成可验收的镜头单。** 开头先写用途与观众：“为夜间城市里的汽车爱好者制作竖屏快剪中的质感空镜”；随后写景别、机位、焦段和主体识别锚点；动作按时间写清起止拍点，相机只留一个运动；灯光分主光、辅光/轮廓光、反射/阴影控制；色彩给 3–4 个具体锚点与克制的质感修饰；声音分别说明环境、拟音、音乐进入或留白；最后写连续性引用、结尾停在哪个姿态以及负面约束。负面约束优先排除额外品牌、错误文字、轮辐或灯形变化、橡皮泥车身、无意义切镜和风格漂移；不要只堆“史诗、超高清、大师级”这类不可验收的词。若动作失败，先删背景、固定相机，只保留主体一个清楚动作；若画风接近而材质不对，保留原结果作参考，仅改灯光或一个色彩锚点，不同时重写全部变量。【推断，依据官方提示指南】

**把六个访谈答案编译进剪辑表。** 片长决定叙事弧与镜头预算：15 秒只留一个卖点和一个回报，30 秒才容得下揭示、证明、再升级与收束，60 秒必须让段落和能量一起变化。画幅决定取景语法：竖屏先保护一个焦点、纵向线条与上下 UI，横屏利用横向运动和左右并置。风格是镜头高度、运动、剪辑、字体、材质与声音的共同约定，不能简化成滤镜名。色彩决定明暗和重音角色，并反向约束字体颜色、服装、车漆与肤色。人群决定信息密度、证据类型、术语、语速和停留长度，不能只换“年轻或高端”的标签。剪辑手法决定动作与节拍的耦合：重拍快切强调命中与对比，变速强调峰值前后的呼吸，匹配剪辑强调运动矢量和形状，电影叙事允许多个鼓点跨过同一镜头，动能排版让文字语法领先画面。【推断】

**汽车镜头的逐项验收。** 造型镜头看漆面高光有没有从亮到暗的连续层次，肩线、腰线、轮拱轮廓是否读得出，背景和摄影师倒影是否进入车漆；证据镜头看轮辐数量、灯组几何、格栅/徽标、透镜左右对称、内饰缝线是否随运动保持结构；运动镜头看轮子转向与地面方向、相对速度、背景视差、运动模糊是否一致，慢放段有没有辐条融化、车体呼吸、反射跳变或胶水帧；声音看动力形式、路面、视角、远近和动作是否因果一致。生成或插帧素材只要在关键识别区出现结构漂移，就不能靠加锐化、加颗粒或再加一层故障遮掩，应换回实拍、授权模型、更短或更稳的镜头。对真实车型的评测与宣传，画面不能伪造不存在的功能、性能或测试结果。【专业+推断】

**六种色彩取向的落地边界。** 暖回忆可用墨褐、暖纸、琥珀、鼠尾草与暗棕，保护肤色，把颗粒和轻光晕放在真实高光周围；冷克制用午夜蓝、钢蓝、雾蓝和冷白，但保留一个暖肤色或暖灯锚点，避免整张脸发青；东方雅致用墨、宣纸、茶褐、青玉，朱砂只点题，纹样与器物需考据；霓虹高能可用近黑海军蓝、电蓝或紫、洋红与暖白，重音面积少、高光有层次，并准备低闪烁版；清透生活用林绿、鼠尾草、亚麻、晴空与蜂蜜色，低对比但不发灰；极简高级用石墨、枪灰、香槟金、珍珠白或钴蓝大色块，硬边干净、金不涂成纯黄、暗部不死黑。无论哪组，先做曝光与白平衡的共同基线，再套风格；用波形和矢量示波器看肤色、天空、漆面和黑位，单镜不必把色板所有颜色都用满。【推断，具体色值见项目 recipes】

**混音的施工顺序。** 第一步只放对白、旁白或主音乐，确认故事在声音上成立；第二步铺连续环境底噪与空间感，让镜头切换不等于声场跳变；第三步按动作加接触、轮胎、布料、金属等拟音；第四步才给上升、滑掠、冲击与 drop 加设计声；最后做整体响度、真峰值、单声道兼容和手机外放检查。旁白出现时通过均衡、音量自动化或侧链让配乐让位，而不是把全部声音一起推大。一个切点没有物理声源、没有节奏目的、也没有情绪理由时，不加 whoosh；一个 drop 同时堆 riser、爆炸、金属、闪白和故障，常比留半拍安静更弱。【推断】

**原创与模板的界线。** 可以学习硬切的比例、动作命中重音、冷暖对照或某种字体层级，但不能把爆款片的独特镜头序列、音乐、字幕文案、角色、品牌标识或整段视觉母题换个水印就发布。原创辨识度不等于每镜都发明新特效，而是让一个可重复的视觉母题与一个听觉母题在全片出现两到四次，并在峰值发生一次清楚变形或兑现。三个候选方案若只是色相不同，不算三种创作方向；应至少在节奏中位数、镜头语法、字体气质或声音方向中的两项上真正不同。生成式模型的输出也要记录模型、提示、种子/任务编号、许可与人工改动，方便回溯和说明来源。【推断】

## 10. 交给导演层的检查表

1. 先写创作命题、受众假设与单片情绪，再从目录选一个主风格，最多一个辅风格；辅助风格只借一个子系统（色彩/字体/运动/声音其一），否则会互相稀释。【推断】
2. 无素材时先做 3 秒动态 style proof：同一句标题、同一主体/抽象镜头、一个转场、一个声音 hit；它检验的是运动后的整体气质，色卡不足以定方案。需要给三个真正不同的方向时，改变节奏中位数、字体、转场与音乐，而不是只换色相。【推断】
3. 自检八问：第一帧为何停？每 3–5 秒新增什么？切点动作/情绪动机是什么？峰值是否声画同步？观众能否复述主体/一句主张？最坏帧是否读得完？有无专属母题？许可、AI 披露与低刺激版在哪里？【推断】
4. 自动质检只兜底可测项：时长/分辨率/帧率/响度/峰值/冻结/黑帧、镜头时长分布、强拍偏差、字幕 cps/行数、安全区、最坏帧对比、闪烁频率、曝光/色彩漂移。审美仍要由能看图听片的导演或用户复核；量化通过不代表好看。【推断】

## 11. 优先回看的一手来源

1. [OpenAI Cookbook · Sora 2 Prompting Guide](https://developers.openai.com/cookbook/examples/sora/sora2_prompting_guide.md) — 单镜块、动作拍点、灯光/色彩连续性；官方。
2. [Runway · Image to Video Prompting Guide](https://help.runwayml.com/hc/en-us/articles/48324313115155-Image-to-Video-Prompting-Guide) — 图定风格、文本定运动、续拍；官方。
3. [Kling 4.0 使用手册](https://klingai.com/document-api/api/usage-guide/kling-4-0.md) — 关键帧/参考职责/限制；官方，能力随版本变化。
4. [ASC · Car Talk: Employing Reflections in Lighting Automobiles](https://theasc.com/post/shot-craft/car-talk/) — 大柔光面塑形与反射控制；专业一手。
5. [Porsche · Filming cars with Jeff Zwart](https://newsroom.porsche.com/en_AU/2020/sport-lifestyle/porsche-masterclass-part-8-filming-cars-jeff-zwart-21039.html) — 机位、焦段与相对速度；专业一手。
6. [Mark Mangini · Designing a Car Chase](https://www.markmangini.com/Mark_Mangini/Blog/Entries/2022/4/19_Designing_a_Car_Chase.html) — 车戏五层声景与变化；专业一手。
7. [CapCut · How to Sync Video Clips to the Beat](https://www.capcut.com/resource/how-to-sync-music-to-video-beats-in-capcut) — 动作命中重音、不要每拍都切；工具官方。
8. [Adobe · Time Remapping](https://helpx.adobe.com/premiere/desktop/edit-projects/change-clip-speed/change-clip-speed-and-duration-using-time-remapping.html) — 变速曲线与伪影预览；工具官方。
9. [抖音星图 · 内容制作规范与优质建议](https://www.xingtu.cn/help-center/facilitator/119192) — 声画、版权、AI 数字人、未成年人；平台官方。
10. [抖音电商学习中心 · 新作者成长进阶宝典](https://school.jinritemai.com/doudian/web/articlev0/aJNmGuahfT4d) — 商业人群、脚本/封面/景别基础；平台官方。
11. [Material Design 3 · Easing and duration](https://m3.material.io/styles/motion/easing-and-duration/tokens-specs) — 动效曲线和时长 token；设计系统官方。
12. [WCAG 2.2 · Contrast Minimum](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html) 与 [Three Flashes](https://www.w3.org/WAI/WCAG22/quickref/?versions=2.2#seizures_and_physical_reactions) — 文字对比与光敏安全；标准。
13. [Netflix · Chinese Simplified Timed Text Style Guide](https://partnerhelp.netflixstudios.com/hc/en-us/articles/215986007-Chinese-Simplified-Timed-Text-Style-Guide) — 简体中文字幕行数/读速/避让；专业规范。
14. [Lightricks/LTX-2](https://github.com/Lightricks/LTX-2)、[Wan2.2](https://github.com/Wan-Video/Wan2.2)、[HunyuanVideo-1.5](https://github.com/Tencent-Hunyuan/HunyuanVideo-1.5)、[OpenChatCut](https://github.com/0xsline/OpenChatCut)、[ViMax](https://github.com/HKUDS/ViMax) — 开源后端与许可边界；仓库一手。

这些证据足以指导可读、可同步、可追溯的审美决策，但没有任何来源证明某个颜色、滤镜或切速能保证爆款。质量迭代必须回到真实成片、用户反馈和经授权的前 1–3 秒留存/完播/重播数据。
