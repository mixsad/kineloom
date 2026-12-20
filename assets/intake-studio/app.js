(() => {
  'use strict';
  const $ = (s) => document.querySelector(s);
  const content = $('#content');
  const stepsEl = $('#steps');
  const backBtn = $('#back');
  const toast = $('#toast');
  let catalog;
  let step = -1;
  let submitting = false;
  let result = null;
  const state = { duration: null, orientation: null, style: null, color: null, audience: null, editing: null, copy: { subject: '', hook: '', turn: '', payoff: '', cta: '' }, notes: '', projectName: '' };

  const QUESTIONS = [
    { key: 'duration', kicker: '01 / LENGTH · 片长', title: '先决定，这支片子要占观众多少时间？', lede: '短不是把长片剪短，而是只留下最有力的一次呼吸。若无特殊要求，30 秒能装下完整钩子、升级与回报。', type: 'duration', layout: 'four' },
    { key: 'orientation', kicker: '02 / CANVAS · 画幅', title: '观众会在哪里，以什么姿势遇见它？', lede: '竖屏侵占感官，适合滑动信息流里的第一眼；横屏容纳空间与并置，适合完整叙事、品牌片与大屏。', type: 'orientation', layout: 'three' },
    { key: 'style', kicker: '03 / WORLD · 风格', title: '你想让哪一个小世界，从第一帧开始成立？', lede: '风格是视觉母题、运动、字体和声音的共同约定。先选最接近直觉的那个，我们会在简报里把它翻译成可执行参数。', type: 'style', layout: 'styles' },
    { key: 'color', kicker: '04 / PALETTE · 色彩', title: '情绪先是什么颜色？', lede: '色彩不是最后套一层滤镜：它决定暗部藏什么、光线往哪偏，以及哪一种颜色有资格成为视觉重音。', type: 'color', layout: 'colors' },
    { key: 'audience', kicker: '05 / AUDIENCE · 人群', title: '这条片子，是说给谁听的？', lede: '同一辆车、同一段情绪，对懂机械的人要讲细节，对寻找共鸣的人要讲处境。人群决定信息密度、语气和停留理由。', type: 'audience', layout: 'people' },
    { key: 'editing', kicker: '06 / GRAMMAR · 手法', title: '镜头之间，用什么语法说话？', lede: '卡点、变速、匹配、留白都只是手段。选一个主要语法，让“切”有理由，让每一次加速都能被感知。', type: 'editing', layout: 'people' }
  ];

  const STYLE_ORDER = ['velocity_noir', 'film_diary', 'kinetic_swiss', 'editorial_chrome', 'dreamcore_soft', 'y2k_chrome', 'sunset_roadfilm', 'ink_poetry', 'tech_launch', 'brutal_collage', 'luxury_blackgold', 'sport_pulse'];
  let stylesExpanded = false;

  const esc = (v) => String(v ?? '').replace(/[&<>'"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' }[c]));
  const pulse = (ms = 180) => new Promise((r) => setTimeout(r, ms));
  function showToast(message) { toast.textContent = message; toast.classList.add('show'); clearTimeout(showToast.t); showToast.t = setTimeout(() => toast.classList.remove('show'), 2200); }

  function sat(hex) {
    const n = parseInt(hex.slice(1), 16); const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255; const mx = Math.max(r, g, b), mn = Math.min(r, g, b); return (mx - mn) / 255 * (mx / 255);
  }
  function applyPalette(id) {
    const p = catalog.palettes[id];
    if (!p) return;
    const chosen = [...p.swatches].sort((a, b) => sat(b) - sat(a));
    document.documentElement.style.setProperty('--accent', chosen[0]);
    document.documentElement.style.setProperty('--accent2', chosen[1] || chosen[0]);
  }

  function optionList(question) {
    const table = { duration: catalog.durations, orientation: catalog.orientations, style: catalog.styles, color: catalog.palettes, audience: catalog.audiences, editing: catalog.edits }[question.type];
    if (question.type === 'style') {
      let ids = STYLE_ORDER.filter((id) => table[id]);
      for (const id of Object.keys(table)) if (!ids.includes(id)) ids.push(id);
      if (!stylesExpanded) ids = ids.slice(0, 6);
      return ids;
    }
    return Object.keys(table);
  }

  function choiceCard(question, id, index) {
    const item = { duration: catalog.durations, orientation: catalog.orientations, style: catalog.styles, color: catalog.palettes, audience: catalog.audiences, editing: catalog.edits }[question.type][id];
    const picked = state[question.key] === id ? ' picked' : '';
    if (question.type === 'duration') return `<button type="button" class="choice${picked}" data-id="${id}"><div class="num">${esc(id)}<small style="display:inline;font:600 12px sans-serif;color:#989ba6;margin-left:4px">秒</small></div><strong>${esc(item.label.split('·')[1]?.trim() || item.label)}</strong><small>${esc(item.best_for)}</small></button>`;
    if (question.type === 'orientation') return `<button type="button" class="choice${picked}" data-id="${id}"><div class="framewrap"><i class="frame ${id}"></i><div><strong>${esc(item.label.split(' ')[0])}</strong><small>${esc(item.ratio)} · ${item.width}×${item.height}<br>${item.platforms.slice(0, 3).join(' · ')}</small></div></div></button>`;
    if (question.type === 'style') {
      const glyphClass = item.en === 'Editorial Chrome' || item.en === 'Film Diary' ? '' : (item.type.display === 'condensed_bold' ? 'condensed' : 'sans');
      const glyph = { velocity_noir: 'V', film_diary: 'F', kinetic_swiss: 'K', editorial_chrome: 'E', dreamcore_soft: 'D', y2k_chrome: 'Y', sunset_roadfilm: 'S', ink_poetry: '墨', tech_launch: 'T', brutal_collage: 'B', luxury_blackgold: 'L', sport_pulse: 'P' }[id] || item.en[0];
      return `<button type="button" class="choice style-card${picked}" data-id="${id}"><span class="style-glyph ${glyphClass}">${esc(glyph)}</span><strong>${esc(item.label)}</strong><div class="en">${esc(item.en)}</div><small class="style-note">${esc(item.thesis)}</small></button>`;
    }
    if (question.type === 'color') return `<button type="button" class="choice color-card${picked}" data-id="${id}"><div class="swatches">${item.swatches.map((c) => `<i style="background:${esc(c)}"></i>`).join('')}</div><strong>${esc(item.label)}</strong><div class="en">${esc(item.en)}</div><small>${esc(item.description)}</small></button>`;
    if (question.type === 'audience') return `<button type="button" class="choice people-card${picked}" data-id="${id}"><strong>${esc(item.label)}</strong><small class="need">${esc(item.need)}</small><small>${esc(item.tone)}</small></button>`;
    return `<button type="button" class="choice edit-card people-card${picked}" data-id="${id}" data-index="0${index + 1}"><strong>${esc(item.label)}</strong><small class="need">${esc(item.thesis)}</small></button>`;
  }

  function renderProgress() {
    stepsEl.innerHTML = QUESTIONS.map((_, i) => `<i class="${step > i || step > 5 ? 'done' : ''}${step === i ? ' now' : ''}"></i>`).join('');
    backBtn.disabled = step <= -1 || submitting;
    $('#foot-right').textContent = step < 0 ? 'READY' : step < 6 ? `${step + 1} / 6` : step === 6 ? 'OPTIONAL' : 'SAVED';
  }

  function render() {
    renderProgress();
    content.classList.remove('enter'); void content.offsetWidth; content.classList.add('enter');
    if (step === -1) return renderWelcome();
    if (step === 6) return renderOptional();
    if (step === 7) return renderSuccess();
    const q = QUESTIONS[step];
    const ids = optionList(q);
    content.innerHTML = `<div class="kicker">${esc(q.kicker)}</div><h2 id="q-title">${esc(q.title)}</h2><p class="lede">${esc(q.lede)}</p><div class="choices ${q.layout}" id="choices">${ids.map((id, i) => choiceCard(q, id, i)).join('')}</div>${q.type === 'style' ? `<div class="more-row"><button class="more" id="more" type="button">${stylesExpanded ? '收起风格' : `展开全部 ${Object.keys(catalog.styles).length} 种风格`}</button></div>` : ''}`;
    content.scrollTop = 0;
    content.querySelectorAll('.choice').forEach((btn) => btn.addEventListener('click', () => choose(btn.dataset.id)));
    const more = $('#more'); if (more) more.addEventListener('click', () => { stylesExpanded = !stylesExpanded; render(); });
  }

  function renderWelcome() {
    $('#foot-left').textContent = 'KINELOOM';
    content.innerHTML = `<div class="kicker">CREATIVE INTAKE · 导演访谈</div><h2>先别急着打开剪辑软件。</h2><p class="lede">好片子在第一个镜头出现之前就已经决定了大半。接下来只有六个问题：我会根据你的答案，自动匹配风格 token、镜头节奏、配色、字体与声音，再把它们写成一条可执行、可修改、可质检的时间线。</p><div class="welcome-stats"><div><b>06</b><span>创作问题</span></div><div><b>60″</b><span>大约用时</span></div><div><b>100%</b><span>本地保存</span></div></div><div class="actions"><span></span><button class="primary" id="start" type="button">开始访谈 <span>→</span></button></div>`;
    $('#start').addEventListener('click', () => { step = 0; render(); });
    setTimeout(() => $('#start')?.focus(), 120);
  }

  async function choose(id) {
    if (submitting || step < 0 || step > 5) return;
    const q = QUESTIONS[step]; state[q.key] = id; if (q.key === 'color') applyPalette(id);
    content.querySelectorAll('.choice').forEach((b) => b.classList.toggle('picked', b.dataset.id === id));
    await pulse(170); step += 1; render();
  }

  function renderOptional() {
    $('#foot-left').textContent = 'OPTIONAL · 可留空，导演会按已选方向原创';
    const labels = ['hook', 'turn', 'payoff', 'cta'];
    const placeholders = { hook: '例：NIGHT / IN / MOTION', turn: '', payoff: '例：OWN THE NIGHT', cta: '例：现在，轮到你的夜晚' };
    content.innerHTML = `<div class="kicker">07 / BRIEF · 选填</div><h2>最后，给导演一点你的语言。</h2><p class="lede">可以全部留空。若你有品牌事实、必须出现的主张或已经写好的标题，填在这里；我只会使用你给出的真实信息，不会替你编造卖点。</p><div class="optional"><div class="field"><label for="subject">主题 / 产品 / 一句话故事</label><input id="subject" autocomplete="off" placeholder="例：一台电动轿跑的城市夜行" value="${esc(state.copy.subject)}"></div><div class="field"><label for="projectName">项目名（可选）</label><input id="projectName" autocomplete="off" placeholder="例：夜行脉冲" value="${esc(state.projectName)}"></div>${labels.map((key) => `<div class="field wide"><label for="${key}">${({ hook: '开场标题 / HOOK', turn: '转折句（可选）', payoff: '收束标题 / PAYOFF', cta: '行动邀请或品牌落款（可选）' })[key]}</label><input id="${key}" autocomplete="off" placeholder="${esc(placeholders[key])}" value="${esc(state.copy[key])}"></div>`).join('')}<div class="field wide"><label for="notes">补充备注</label><textarea id="notes" placeholder="素材位置、参考方向、已有软件、必须避免的元素……">${esc(state.notes)}</textarea></div></div><div class="actions"><button class="skip" id="skip" type="button">跳过，直接生成创作简报</button><button class="submit" id="submit" type="button">生成创作简报 <span>→</span></button></div>`;
    $('#skip').addEventListener('click', submit); $('#submit').addEventListener('click', () => { readOptional(); submit(); });
  }

  function readOptional() {
    state.copy.subject = $('#subject')?.value.trim() || ''; state.projectName = $('#projectName')?.value.trim() || ''; state.notes = $('#notes')?.value.trim() || ''; for (const k of ['hook', 'turn', 'payoff', 'cta']) state.copy[k] = $(`#${k}`)?.value.trim() || '';
  }

  async function submit() {
    if (submitting) return; if (step === 6) readOptional(); submitting = true; backBtn.disabled = true; const buttons = content.querySelectorAll('button'); buttons.forEach((b) => b.disabled = true);
    const payload = { schema_version: '1.0', source: 'kineloom intake-studio', submitted_at: new Date().toISOString(), duration: Number(state.duration), orientation: state.orientation, style: state.style, color: state.color, audience: state.audience, editing: state.editing, copy: state.copy, notes: state.notes, project: { name: state.projectName || state.copy.subject || 'KineLoom 项目' } };
    try {
      const response = await fetch('/api/submit', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      const data = await response.json(); if (!response.ok) throw new Error(data.error || '保存失败'); result = data; step = 7; render();
    } catch (error) { showToast(error.message || '无法连接本地服务'); submitting = false; buttons.forEach((b) => b.disabled = false); backBtn.disabled = false; }
  }

  function renderSuccess() {
    $('#foot-left').textContent = 'BRIEF LOCKED · 现在交给导演';
    const b = result?.brief || {}; const labels = b.choice_labels || {};
    content.innerHTML = `<div class="success-orb">✓</div><div class="kicker">CREATIVE BRIEF SAVED</div><h2>方向已经清楚，<br>接下来交给画面。</h2><p class="lede">六个答案已经写进本地创作简报。回到 Agent，导演会继续检测工具、拆解需求、匹配资源、编排镜头并完成渲染与质检。</p><div class="summary">${[['片长', labels.duration], ['画幅', labels.orientation], ['风格', labels.style], ['色彩', labels.color], ['人群', labels.audience], ['手法', labels.editing]].map(([k, v]) => `<div class="sum"><span>${k}</span><strong>${esc(v || '—')}</strong></div>`).join('')}</div><div class="actions"><span style="font-size:11px;color:#777b88">${esc(result?.path || 'creative_brief.json')}</span><button class="primary" id="done" type="button">完成 <span>✓</span></button></div>`;
    $('#done').addEventListener('click', () => { showToast('已保存。回到 Agent 说“继续”即可'); }); setTimeout(() => $('#done')?.focus(), 120);
  }

  backBtn.addEventListener('click', () => { if (submitting) return; if (step === 6) readOptional(); if (step > -1) { step -= 1; render(); } });
  document.addEventListener('keydown', (e) => {
    if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) { if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') { readOptional(); submit(); } return; }
    if (step === -1 && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); step = 0; render(); return; }
    if (step === 6 && (e.key === 'Enter')) { e.preventDefault(); readOptional(); submit(); return; }
    if (step >= 0 && step < 6 && /^[1-9]$/.test(e.key)) { const choices = content.querySelectorAll('.choice'); const target = choices[Number(e.key) - 1]; if (target) { e.preventDefault(); choose(target.dataset.id); } }
    if (e.key === 'Backspace' && step > -1 && !submitting) { e.preventDefault(); step -= 1; render(); }
  });

  fetch('/api/catalog').then((r) => { if (!r.ok) throw new Error('目录加载失败'); return r.json(); }).then((data) => { catalog = data; render(); }).catch((error) => { content.innerHTML = `<div class="kicker">CONNECTION ERROR</div><h2>访谈室没有加载成功。</h2><p class="lede">${esc(error.message)}。请确认你是从 <code>director.py intake</code> 启动的本地地址打开此页面。</p>`; });
})();
