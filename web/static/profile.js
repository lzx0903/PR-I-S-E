/**
 * PR.I.S.E. 用户档案模块 v2 —— 拆解式设计
 * - 快速录入区：自由文本（"说一段自我介绍"）+ 图片上传（本地 OCR 提取文字）→ AI 解析归档
 * - 分区表单：基本信息 / 背景经历 / 人格特征
 * - 人格：大五主推（滑块自填 + 量表实测）、MBTI 轻填、八维折叠进阶
 * - localStorage 存档；暴露 window.PRISE.profile.get() 供主流程作上下文
 */
(function () {
  const STORE_KEY = "prise.profile.v1";

  const DEFAULT_PROFILE = {
    basic: { name: "", age: "", gender: "", location: "", industry: "", status: "" },
    background: { education: "", experience: "", skills: "", resources: "" },
    personality: {
      bigFive: { O: null, C: null, E: null, A: null, N: null },
      jung: { Se: null, Si: null, Ne: null, Ni: null, Te: null, Ti: null, Fe: null, Fi: null },
      mbti: "",
      source: "",
    },
    // ===== 深层档案（v2）=====
    observations: [],   // L2 观测层：每次 L1 隐性信号沉淀 {ts, goal, signals, answers}
    predictions: [],    // L3 历史层：预测记录 {id, ts, goal, probability, achieved, ...}
    insights: null,     // L4 模式层：LLM 提炼的综合画像 {patterns, calibration, summary, ts}
    meta: { created_at: null, updated_at: null },
  };

  const MAX_OBSERVATIONS = 50;
  const MAX_PREDICTIONS = 30;

  const BIG_FIVE_DIM = [
    { key: "O", name: "开放性 Openness", desc: "想象、好奇、求新" },
    { key: "C", name: "尽责性 Conscientiousness", desc: "自律、有序、可靠" },
    { key: "E", name: "外向性 Extraversion", desc: "热情、社交、活跃" },
    { key: "A", name: "宜人性 Agreeableness", desc: "信任、利他、合作" },
    { key: "N", name: "神经质 Neuroticism", desc: "焦虑、情绪波动" },
  ];

  const JUNG_FUNC = [
    { key: "Se", name: "外倾感觉" }, { key: "Si", name: "内倾感觉" },
    { key: "Ne", name: "外倾直觉" }, { key: "Ni", name: "内倾直觉" },
    { key: "Te", name: "外倾思考" }, { key: "Ti", name: "内倾思考" },
    { key: "Fe", name: "外倾情感" }, { key: "Fi", name: "内倾情感" },
  ];

  // ===== 人格归一化层：三套系统统一到大五 =====
  // 优先级：大五（实测/自填/推断）> 荣格八维换算 > 无（中值）
  // 八维→大五映射（基于 McCrae & Costa 1989 相关研究的近似换算）：
  //   O ← 直觉功能 (Ne+Ni)/2；C ← 计划/秩序功能 (Te+Si)/2
  //   E ← 外倾功能能量 50+((Se+Fe)-(Si+Fi))/4；A ← 情感功能 (Fe+Fi)/2
  //   N ← 八维无对应维度，取中值 50（不臆造）
  function resolveBigFive(p) {
    const bf = p.personality.bigFive, jg = p.personality.jung;
    const bfVals = Object.values(bf);
    const bfHas = p.personality.source === "tested" || bfVals.some(v => v != null && v !== 50);
    if (bfHas) {
      const srcLabel = p.personality.source === "tested" ? "实测" : p.personality.source === "mixed" ? "实测+自填" : "自填";
      return { values: { ...bf }, source: "bigfive", label: srcLabel };
    }
    const jgVals = Object.values(jg);
    if (jgVals.filter(v => v != null && v !== 50).length >= 4) {
      const g = (a, b) => Math.round(((jg[a] ?? 50) + (jg[b] ?? 50)) / 2);
      return {
        values: {
          O: g("Ne", "Ni"),
          C: g("Te", "Si"),
          E: Math.max(0, Math.min(100, Math.round(50 + (((jg.Se ?? 50) + (jg.Fe ?? 50)) - ((jg.Si ?? 50) + (jg.Fi ?? 50))) / 4))),
          A: g("Fe", "Fi"),
          N: 50,  // 八维无法映射神经质，取中值
        },
        source: "jung_converted",
        label: "八维换算",
      };
    }
    return null;
  }

  const BIG_FIVE_ITEMS = [
    { id: 1, text: "我富有想象力", dim: "O", reverse: false },
    { id: 2, text: "我喜欢思考、探索各种想法", dim: "O", reverse: false },
    { id: 3, text: "我对许多不同的事物都感到好奇", dim: "O", reverse: false },
    { id: 4, text: "我更偏好实际的而非抽象的内容", dim: "O", reverse: true },
    { id: 5, text: "我很少关注艺术或美学", dim: "O", reverse: true },
    { id: 6, text: "我做事缺乏创造力", dim: "O", reverse: true },
    { id: 7, text: "我做事有条理、有计划", dim: "C", reverse: false },
    { id: 8, text: "我能坚持完成任务直到完成", dim: "C", reverse: false },
    { id: 9, text: "我注重细节", dim: "C", reverse: false },
    { id: 10, text: "我经常拖延事情", dim: "C", reverse: true },
    { id: 11, text: "我常常半途而废", dim: "C", reverse: true },
    { id: 12, text: "我的生活常常一团糟", dim: "C", reverse: true },
    { id: 13, text: "我觉得与人交往充满活力", dim: "E", reverse: false },
    { id: 14, text: "我是个健谈的人", dim: "E", reverse: false },
    { id: 15, text: "我容易在人群中成为焦点", dim: "E", reverse: false },
    { id: 16, text: "我倾向于独处", dim: "E", reverse: true },
    { id: 17, text: "我很少主动发起对话", dim: "E", reverse: true },
    { id: 18, text: "我在社交场合常感到不自在", dim: "E", reverse: true },
    { id: 19, text: "我信任别人的善意", dim: "A", reverse: false },
    { id: 20, text: "我乐于帮助他人", dim: "A", reverse: false },
    { id: 21, text: "我关心他人的感受", dim: "A", reverse: false },
    { id: 22, text: "我常与他人发生争执", dim: "A", reverse: true },
    { id: 23, text: "我对他人的动机心存怀疑", dim: "A", reverse: true },
    { id: 24, text: "我冷漠、对人缺乏同情", dim: "A", reverse: true },
    { id: 25, text: "我容易感到焦虑", dim: "N", reverse: false },
    { id: 26, text: "我的情绪常常起伏不定", dim: "N", reverse: false },
    { id: 27, text: "我容易被压力压垮", dim: "N", reverse: false },
    { id: 28, text: "我在压力下也能保持冷静", dim: "N", reverse: true },
    { id: 29, text: "我情绪稳定，不易心烦意乱", dim: "N", reverse: true },
    { id: 30, text: "我很少感到沮丧或低落", dim: "N", reverse: true },
  ];

  const JUNG_ITEMS = [
    { id: 1, text: "我善于关注当下的细节与感官体验", func: "Se" },
    { id: 2, text: "我享受美食、美景等具体的感官刺激", func: "Se" },
    { id: 3, text: "我行动力强，活在当下", func: "Se" },
    { id: 4, text: "我重视过往经验与记忆", func: "Si" },
    { id: 5, text: "我能察觉身体内部细微的不适", func: "Si" },
    { id: 6, text: "我习惯将当下与过去对比", func: "Si" },
    { id: 7, text: "我脑中常冒出新点子和可能性", func: "Ne" },
    { id: 8, text: "我喜欢头脑风暴、发散思考", func: "Ne" },
    { id: 9, text: "我常设想多种未来情景", func: "Ne" },
    { id: 10, text: "我常有预感式的直觉判断", func: "Ni" },
    { id: 11, text: "我关注事物的深层含义与规律", func: "Ni" },
    { id: 12, text: "我依赖内在的洞察而非外部信息", func: "Ni" },
    { id: 13, text: "我善于组织和规划事务以提高效率", func: "Te" },
    { id: 14, text: "我做决定时优先考虑客观逻辑", func: "Te" },
    { id: 15, text: "我喜欢用数据和标准衡量事情", func: "Te" },
    { id: 16, text: "我需要先在内部理清逻辑才行动", func: "Ti" },
    { id: 17, text: "我常为了弄懂原理而钻研", func: "Ti" },
    { id: 18, text: "我对不一致的说法很敏感", func: "Ti" },
    { id: 19, text: "我很容易感知他人的情绪", func: "Fe" },
    { id: 20, text: "我重视人际和谐，避免冲突", func: "Fe" },
    { id: 21, text: "我常主动照顾别人的感受", func: "Fe" },
    { id: 22, text: "我忠于自己的内在价值观", func: "Fi" },
    { id: 23, text: "我做事要对得起自己的良心", func: "Fi" },
    { id: 24, text: "我不轻易被他人意见左右", func: "Fi" },
  ];

  // ===== localStorage 存取 =====
  function load() {
    try {
      const raw = localStorage.getItem(STORE_KEY);
      if (!raw) return structuredClone(DEFAULT_PROFILE);
      const p = JSON.parse(raw);
      // 合并默认结构（防止旧档案缺字段）
      return {
        basic: { ...DEFAULT_PROFILE.basic, ...p.basic },
        background: { ...DEFAULT_PROFILE.background, ...p.background },
        personality: {
          ...DEFAULT_PROFILE.personality, ...p.personality,
          bigFive: { ...DEFAULT_PROFILE.personality.bigFive, ...(p.personality||{}).bigFive },
          jung: { ...DEFAULT_PROFILE.personality.jung, ...(p.personality||{}).jung },
        },
        observations: Array.isArray(p.observations) ? p.observations : [],
        predictions: Array.isArray(p.predictions) ? p.predictions : [],
        insights: p.insights || null,
        meta: { ...DEFAULT_PROFILE.meta, ...p.meta },
      };
    } catch (e) {
      return structuredClone(DEFAULT_PROFILE);
    }
  }
  function save(profile) {
    profile.meta.updated_at = new Date().toISOString();
    if (!profile.meta.created_at) profile.meta.created_at = profile.meta.updated_at;
    localStorage.setItem(STORE_KEY, JSON.stringify(profile));
  }

  function esc(s) { const d = document.createElement("div"); d.textContent = s == null ? "" : String(s); return d.innerHTML; }
  const $ = (id) => document.getElementById(id);

  // ===== 主渲染 =====
  function render() {
    const mount = document.getElementById("profile-mount");
    if (!mount) return;
    const p = load();
    const bf = p.personality.bigFive, jg = p.personality.jung;

    const bfSliders = BIG_FIVE_DIM.map(d => `
      <div class="pf-scale">
        <label>${d.name} <span class="var-meta">${d.desc}</span></label>
        <div class="scale-row">
          <span class="scale-label">低</span>
          <input type="range" min="0" max="100" value="${bf[d.key] ?? 50}" id="pf-bf-${d.key}" oninput="$('pf-bfv-${d.key}').textContent=this.value">
          <span class="scale-val" id="pf-bfv-${d.key}">${bf[d.key] ?? 50}</span>
          <span class="scale-label">高</span>
        </div>
      </div>`).join("");

    const jgSliders = JUNG_FUNC.map(f => `
      <div class="pf-scale pf-jung">
        <label>${f.key} <span class="var-meta">${f.name}</span></label>
        <div class="scale-row">
          <span class="scale-label">弱</span>
          <input type="range" min="0" max="100" value="${jg[f.key] ?? 50}" id="pf-jg-${f.key}" oninput="$('pf-jgv-${f.key}').textContent=this.value">
          <span class="scale-val" id="pf-jgv-${f.key}">${jg[f.key] ?? 50}</span>
          <span class="scale-label">强</span>
        </div>
      </div>`).join("");

    mount.innerHTML = `
      <div class="card" id="profile-card">
        <div class="layer-title" style="display:flex;justify-content:space-between;align-items:center;cursor:pointer" onclick="document.getElementById('profile-body').classList.toggle('hidden')">
          <span>👤 用户档案</span>
          <span class="var-meta" id="profile-status">${p.meta.updated_at ? "已建档 · " + (p.personality.source || "自填") : "未建档"}</span>
        </div>
        <div id="profile-body">
          <p class="var-meta" style="margin:8px 0">档案信息将作为预测上下文，让变量框架与环境估计更贴合你。数据仅存本地。</p>

          <!-- ===== 快速录入区 ===== -->
          <div class="pf-section" style="display:flex;justify-content:space-between;align-items:center">
            <b>⚡ 快速录入</b>
            <span class="var-meta">说一段自我介绍或上传资料图片，AI 自动归档</span>
          </div>
          <textarea id="pf-quick-text" rows="4" placeholder="例如：我叫小林，24岁，在深圳，心理学本科应届毕业，会用SPSS和Python，性格偏内向但做事靠谱，容易焦虑但抗压后恢复快，MBTI是INFJ…"></textarea>
          <div class="row" style="margin-top:8px;flex-wrap:wrap">
            <button class="ghost" style="flex:0 0 auto" id="pf-img-btn" onclick="PRISE.profile.pickImage()">📷 上传图片（简历/证书等）</button>
            <button style="flex:0 0 auto" id="pf-parse-btn" onclick="PRISE.profile.quickParse()">✨ AI 智能归档</button>
            <input type="file" id="pf-img-input" accept="image/*" style="display:none" onchange="PRISE.profile.onImage(this)">
          </div>
          <div id="pf-quick-status" class="var-meta" style="margin-top:6px"></div>
          <div id="pf-img-preview" style="margin-top:8px"></div>

          <!-- ===== 基本信息 ===== -->
          <div class="pf-section"><b>📋 基本信息</b></div>
          <div class="row"><div><label>姓名/昵称</label><input id="pf-name" value="${esc(p.basic.name)}" placeholder="可选"></div>
          <div><label>年龄</label><input id="pf-age" value="${esc(p.basic.age)}" placeholder="如 24"></div></div>
          <div class="row"><div><label>性别</label><input id="pf-gender" value="${esc(p.basic.gender)}" placeholder="可选"></div>
          <div><label>所在地</label><input id="pf-location" value="${esc(p.basic.location)}" placeholder="如 深圳"></div></div>
          <div class="row"><div><label>行业</label><input id="pf-industry" value="${esc(p.basic.industry)}" placeholder="如 互联网"></div>
          <div><label>当前状态</label><input id="pf-status" value="${esc(p.basic.status)}" placeholder="如 应届求职"></div></div>

          <!-- ===== 背景经历 ===== -->
          <div class="pf-section"><b>💼 背景经历</b></div>
          <div><label>教育</label><input id="pf-edu" value="${esc(p.background.education)}" placeholder="如 本科心理学"></div>
          <div><label>经历</label><input id="pf-exp" value="${esc(p.background.experience)}" placeholder="如 1年实习"></div>
          <div><label>核心技能</label><input id="pf-skills" value="${esc(p.background.skills)}" placeholder="如 SPSS、问卷设计"></div>
          <div><label>可调动资源</label><input id="pf-res" value="${esc(p.background.resources)}" placeholder="如 导师推荐、社群"></div>

          <!-- ===== 人格特征 ===== -->
          <div class="pf-section" style="display:flex;justify-content:space-between;align-items:center">
            <b>🧠 人格特征</b>
            <span class="var-meta">三套系统任选导入 · 处理时大五优先</span>
          </div>
          ${resolvedBigFiveLine(p)}

          <div class="var-meta" style="margin-bottom:8px">导入任一体系即可——有哪套填哪套：有实测大五直接用；只有八维会自动换算成大五；MBTI 仅作辅助参考（信效度较低，不参与换算）</div>

          <div class="pf-tabs">
            <button class="ghost pf-tab active" onclick="PRISE.profile.showTab('self')">自填大五</button>
            <button class="ghost pf-tab" onclick="PRISE.profile.runAssessment('bigfive')">实测大五(30题)</button>
            <button class="ghost pf-tab" onclick="PRISE.profile.runAssessment('jung')">实测八维(24题)</button>
          </div>

          <div id="pf-tab-self">
            <div class="var-meta" style="margin-bottom:8px">拖动滑块自评（不确定可保持 50 中值），或用上方量表实测</div>
            ${bfSliders}

            <div class="pf-section" style="margin-top:14px;display:flex;justify-content:space-between;align-items:center">
              <b>MBTI（轻填）</b>
              <span class="var-meta">可选 · 不确定可留空</span>
            </div>
            <input id="pf-mbti" value="${esc(p.personality.mbti)}" placeholder="如 INFJ" style="width:140px;text-transform:uppercase">

            <details style="margin-top:14px">
              <summary class="var-meta" style="cursor:pointer">▸ 进阶：荣格八维自填（可选）</summary>
              <div style="margin-top:10px">${jgSliders}</div>
            </details>
          </div>
          <div id="pf-tab-test" class="hidden"></div>

          <!-- ===== 深层档案：观测 / 历史 / 画像 ===== -->
          <div class="pf-section" style="margin-top:18px;display:flex;justify-content:space-between;align-items:center">
            <b>🧬 深层档案（越用越懂你）</b>
            <span class="var-meta">${p.observations.length} 次观测 · ${p.predictions.length} 次预测</span>
          </div>

          <!-- L2 观测层 -->
          <details ${p.observations.length ? "" : "hidden"}>
            <summary class="var-meta" style="cursor:pointer">▸ 观测记录（L1 隐性信号自动沉淀，${p.observations.length} 条）</summary>
            <div style="margin-top:8px;max-height:200px;overflow-y:auto" id="pf-obs-list">
              ${p.observations.slice(-8).reverse().map(o => `
                <div class="signal">
                  <span class="var-meta">${new Date(o.ts).toLocaleString()} · ${esc(o.goal.slice(0, 24))}</span>
                  ${(o.signals||[]).slice(0, 3).map(s => `<div style="font-size:12px"><span class="sig-type">[${esc(s.signal_type)}]</span> ${esc((s.description||"").slice(0, 60))}</div>`).join("")}
                </div>`).join("") || '<div class="var-meta">暂无</div>'}
            </div>
          </details>

          <!-- L3 历史层：预测历史 + 回填 -->
          <details ${p.predictions.length ? "" : "hidden"} style="margin-top:8px">
            <summary class="var-meta" style="cursor:pointer">▸ 预测历史（回填实际结果可校准系统，${p.predictions.length} 条）</summary>
            <div style="margin-top:8px;max-height:260px;overflow-y:auto">
              ${calibLine(p)}
              ${p.predictions.slice().reverse().map(pr => `
                <div class="signal">
                  <div><b style="font-size:13px">${esc(pr.goal.slice(0, 30))}</b>
                    <span class="var-meta">${new Date(pr.ts).toLocaleDateString()} · 预测 ${Math.round((pr.probability||0)*100)}%</span>
                    ${pr.achieved === true ? '<span style="color:var(--green);font-size:12px">✅ 已达成</span>'
                      : pr.achieved === false ? '<span style="color:var(--red);font-size:12px">❌ 未达成</span>'
                      : `<span style="font-size:11px">
                          <a href="javascript:void(0)" style="color:var(--green)" onclick="PRISE.profile.setOutcome('${pr.id}',true)">✅达成了</a>
                          <a href="javascript:void(0)" style="color:var(--red);margin-left:8px" onclick="PRISE.profile.setOutcome('${pr.id}',false)">❌没成</a>
                        </span>`}
                  </div>
                  ${(pr.blockers||[]).slice(0,2).map(b => `<div class="var-meta" style="font-size:11px">瓶颈：${esc(b[0]||"")}（${b[1]}次）</div>`).join("")}
                </div>`).join("") || '<div class="var-meta">暂无</div>'}
            </div>
          </details>

          <!-- L4 模式层：画像 -->
          <div style="margin-top:10px;padding:10px;background:#0d1320;border-radius:8px" id="pf-insights-box">
            ${p.insights ? insightsHtml(p.insights) : '<div class="var-meta">画像未提炼——积累几次预测后点下方按钮，AI 将从你的观测与历史中提炼稳定模式（如「习惯性高估自我效能」），并用于校正后续预测</div>'}
            <div class="row" style="margin-top:8px">
              <button class="ghost" style="flex:0 0 auto" id="pf-insight-btn" onclick="PRISE.profile.synthesize()">🧬 提炼模式画像</button>
              ${p.insights ? '<span class="var-meta" style="flex:0 0 auto;align-self:center">上次提炼：' + new Date(p.insights.ts).toLocaleString() + '</span>' : ""}
            </div>
          </div>

          <div class="row" style="margin-top:14px">
            <button class="ghost" style="flex:0 0 auto" onclick="PRISE.profile.reset()">清空档案</button>
            <button onclick="PRISE.profile.saveSelf()">保存档案</button>
          </div>
        </div>
      </div>`;
  }

  function showTab(t) {
    document.getElementById("pf-tab-self").classList.toggle("hidden", t !== "self");
  }

  // 归一化状态条：显示当前生效的人格来源与统一后的大五值
  function resolvedBigFiveLine(p) {
    const r = resolveBigFive(p);
    if (!r) {
      return `<div style="padding:8px 12px;background:#101828;border-radius:8px;margin:8px 0;font-size:12px;color:var(--muted)">
        ⚙ 当前无人格数据——预测时仿真角色将用中值人格（不接地）。建议实测大五或填八维。
      </div>`;
    }
    const v = r.values;
    const dimStr = BIG_FIVE_DIM.map(d => `${d.key}=${v[d.key]}`).join(" · ");
    const note = r.source === "jung_converted" ? "（由八维换算；神经质 N 无对应维度，取中值 50）" : "";
    return `<div style="padding:8px 12px;background:#101828;border-radius:8px;margin:8px 0;font-size:12px">
      <b style="color:var(--accent)">⚙ 生效人格：大五（${r.label}）</b>
      <div style="margin-top:4px">${dimStr}${note ? `<div style="color:var(--muted);margin-top:2px">${note}</div>` : ""}</div>
    </div>`;
  }

  // ===== 快速录入：图片 =====
  function pickImage() { $("pf-img-input").click(); }

  function onImage(input) {
    const file = input.files && input.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = (e) => {
      const dataUrl = e.target.result;
      $("pf-img-preview").innerHTML = `<img src="${dataUrl}" style="max-width:100%;max-height:160px;border-radius:8px;border:1px solid var(--border)">`;
      setQuickStatus("图片已加载，正在本地识别文字…", "amber");
      ocrImage(dataUrl);
    };
    reader.readAsDataURL(file);
  }

  // 本地 OCR（Tesseract.js，CDN 按需加载；失败则提示手动输入）
  async function ocrImage(dataUrl) {
    try {
      if (!window.Tesseract) {
        await loadScript("https://cdn.jsdelivr.net/npm/tesseract.js@5/dist/tesseract.min.js");
      }
      const { data } = await window.Tesseract.recognize(dataUrl, "chi_sim+eng", {
        logger: (m) => {
          if (m.status === "recognizing text") setQuickStatus(`识别中… ${Math.round(m.progress * 100)}%`, "amber");
        },
      });
      const text = (data.text || "").trim();
      if (!text) { setQuickStatus("图片中未识别到文字，请直接在上方文本框手动输入", "amber"); return; }
      const cur = $("pf-quick-text").value.trim();
      $("pf-quick-text").value = cur ? cur + "\n" + text : text;
      setQuickStatus(`识别完成，已提取 ${text.length} 字填入文本框（请检查修正后点「AI 智能归档」）`, "ok");
    } catch (e) {
      setQuickStatus("OCR 加载失败（需联网），请直接手动输入文本", "amber");
    }
  }

  function loadScript(src) {
    return new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = src; s.onload = resolve; s.onerror = reject;
      document.head.appendChild(s);
    });
  }

  function setQuickStatus(msg, kind) {
    const el = $("pf-quick-status");
    if (!el) return;
    el.textContent = msg;
    el.style.color = kind === "ok" ? "var(--green)" : kind === "err" ? "var(--red)" : "var(--amber)";
  }

  // ===== 快速录入：AI 解析归档 =====
  async function quickParse() {
    const text = $("pf-quick-text").value.trim();
    if (!text) { setQuickStatus("请先输入自我介绍或上传图片提取文字", "err"); return; }
    const btn = $("pf-parse-btn");
    btn.disabled = true; btn.textContent = "解析中…";
    setQuickStatus("AI 解析中…", "amber");
    try {
      const res = await fetch("/api/profile/parse", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
      });
      const out = await res.json();
      if (out.dry_run) { setQuickStatus("dry-run 模式（未配置 API Key），跳过解析", "err"); return; }
      const filled = applyParsed(out.parsed);
      setQuickStatus(filled > 0 ? `已归档 ${filled} 个字段，请在下方分区检查修正后保存` : "未从文本中提取到新信息", filled > 0 ? "ok" : "amber");
    } catch (e) {
      setQuickStatus("解析失败：" + e.message, "err");
    } finally {
      btn.disabled = false; btn.textContent = "✨ AI 智能归档";
    }
  }

  // 将解析结果填入表单（只填非空值，不覆盖已填内容）
  function applyParsed(parsed) {
    let filled = 0;
    const setVal = (id, v) => {
      if (v == null || v === "") return;
      const el = $(id);
      if (!el || el.value.trim()) return; // 已有值不覆盖
      el.value = String(v);
      filled++;
    };
    const b = parsed.basic || {}, bg = parsed.background || {}, ps = parsed.personality || {};
    setVal("pf-name", b.name); setVal("pf-age", b.age); setVal("pf-gender", b.gender);
    setVal("pf-location", b.location); setVal("pf-industry", b.industry); setVal("pf-status", b.status);
    setVal("pf-edu", bg.education); setVal("pf-exp", bg.experience);
    setVal("pf-skills", bg.skills); setVal("pf-res", bg.resources);
    setVal("pf-mbti", ps.mbti);
    // 大五：填入滑块（仅当文本有明显线索）
    const bf = (ps.big_five || {});
    BIG_FIVE_DIM.forEach(d => {
      const v = bf[d.key];
      if (v != null) {
        const slider = $("pf-bf-" + d.key);
        if (slider) { slider.value = v; const lbl = $("pf-bfv-" + d.key); if (lbl) lbl.textContent = v; }
      }
    });
    return filled;
  }

  // ===== 量表实测 =====
  function runAssessment(type) {
    const items = type === "bigfive" ? BIG_FIVE_ITEMS : JUNG_ITEMS;
    const title = type === "bigfive" ? "大五人格实测" : "荣格八维实测";
    const box = $("pf-tab-test");
    showTab("test");
    box.classList.remove("hidden");
    let answers = new Array(items.length).fill(3);
    let idx = 0;

    function draw() {
      if (idx >= items.length) return finish();
      const it = items[idx];
      box.innerHTML = `
        <div class="pf-test">
          <div class="var-meta">${title} · 第 ${idx + 1}/${items.length} 题</div>
          <div class="pf-q">${esc(it.text)}</div>
          <div class="pf-likert">
            ${[1,2,3,4,5].map(n => `<label class="radio-opt"><input type="radio" name="pf-ans" value="${n}" ${answers[idx]===n?"checked":""} onchange="PRISE.profile._setAns(${idx},this.value)"> ${n}</label>`).join("")}
          </div>
          <div class="var-meta" style="font-size:11px">1=完全不同意 … 5=完全同意</div>
          <div class="row" style="margin-top:12px">
            <button class="ghost" style="flex:0 0 auto" onclick="PRISE.profile._prev(${idx})" ${idx===0?"disabled":""}>上一题</button>
            <button onclick="PRISE.profile._next(${idx})">${idx===items.length-1?"完成":"下一题"}</button>
          </div>
        </div>`;
    }
    function finish() {
      const p = load();
      if (type === "bigfive") {
        BIG_FIVE_DIM.forEach(d => {
          const its = items.filter(x => x.dim === d.key);
          let sum = 0;
          its.forEach(x => { const a = answers[items.indexOf(x)]; sum += x.reverse ? (6 - a) : a; });
          p.personality.bigFive[d.key] = Math.round(((sum / its.length) - 1) / 4 * 100);
        });
        p.personality.source = "tested";
      } else {
        JUNG_FUNC.forEach(f => {
          const its = items.filter(x => x.func === f.key);
          let sum = 0;
          its.forEach(x => { sum += answers[items.indexOf(x)]; });
          p.personality.jung[f.key] = Math.round(((sum / its.length) - 1) / 4 * 100);
        });
        p.personality.source = "tested";
      }
      save(p);
      box.innerHTML = `<div class="pf-test"><b>实测完成，分数已存档</b><div class="var-meta">可切回「自填」查看分数，或继续预测</div>
        <button style="margin-top:10px" onclick="PRISE.profile.showTab('self')">查看结果</button></div>`;
      render();
    }
    window.PRISE.profile._setAns = (i, v) => { answers[i] = parseInt(v); };
    window.PRISE.profile._next = (i) => { if (answers[i] < 1) return; idx = i + 1; draw(); };
    window.PRISE.profile._prev = (i) => { idx = Math.max(0, i - 1); draw(); };
    draw();
  }

  function reset() {
    if (!confirm("清空本地档案？")) return;
    localStorage.removeItem(STORE_KEY);
    render();
  }

  // ===== 保存自填 =====
  function saveSelf() {
    const p = load();
    p.basic = {
      name: $("pf-name").value.trim(), age: $("pf-age").value.trim(),
      gender: $("pf-gender").value.trim(), location: $("pf-location").value.trim(),
      industry: $("pf-industry").value.trim(), status: $("pf-status").value.trim(),
    };
    p.background = {
      education: $("pf-edu").value.trim(), experience: $("pf-exp").value.trim(),
      skills: $("pf-skills").value.trim(), resources: $("pf-res").value.trim(),
    };
    BIG_FIVE_DIM.forEach(d => { p.personality.bigFive[d.key] = parseInt($("pf-bf-"+d.key).value); });
    JUNG_FUNC.forEach(f => { p.personality.jung[f.key] = parseInt($("pf-jg-"+f.key).value); });
    p.personality.mbti = $("pf-mbti").value.trim().toUpperCase();
    p.personality.source = p.personality.source === "tested" ? "mixed" : "self_report";
    save(p);
    render();
  }

  // ===== 暴露：档案摘要（供 L0/L1 上下文与仿真器人格接地） =====
  function get() {
    const p = load();
    const jg = p.personality.jung;
    const resolved = resolveBigFive(p);
    const jgStr = JUNG_FUNC.map(f => `${f.key}=${jg[f.key] ?? "?"}`).join(" ");
    let summary = `基本信息：${p.basic.name||"匿名"}，${p.basic.age||"?"}岁，${p.basic.location||"?"}，${p.basic.industry||"?"}，${p.basic.status||"?"}；` +
      `背景：教育${p.background.education||"?"}，经历${p.background.experience||"?"}，技能${p.background.skills||"?"}；`;
    if (resolved) {
      const rv = resolved.values;
      const bfStr = BIG_FIVE_DIM.map(d => `${d.key}=${rv[d.key]}`).join(" ");
      summary += `大五(${resolved.label}): ${bfStr}`;
      if (resolved.source === "jung_converted") summary += "【此为八维换算结果，N 维无对应取中值】";
      summary += `；原始八维: ${jgStr}`;
    } else {
      summary += `大五: 未提供；八维: ${jgStr}`;
    }
    if (p.personality.mbti) summary += `；MBTI(仅参考): ${p.personality.mbti}`;
    // 模式层画像注入上下文（校正 L0/L3/L4）
    if (p.insights && p.insights.summary) {
      summary += `；【历史模式画像（基于${p.observations.length}次观测与${p.predictions.length}次预测，可信度高于自报）】${p.insights.summary}`;
      (p.insights.patterns||[]).forEach(pt => { summary += `；模式：${pt.pattern}（${pt.evidence||""}）→ 预测校正：${pt.suggestion||""}`; });
    }
    return {
      basic: p.basic,
      background: p.background,
      personality: {
        bigFive: resolved ? resolved.values : p.personality.bigFive,  // 归一化后的大五（仿真器接地用）
        resolvedSource: resolved ? resolved.source : null,           // bigfive | jung_converted | null
        resolvedLabel: resolved ? resolved.label : null,
        jung: jg,
        mbti: p.personality.mbti,
        source: p.personality.source,
      },
      insights: p.insights,
      observations: p.observations,
      predictions: p.predictions,
      summary,
    };
  }

  // ===== L2 观测层：L1 隐性信号沉淀 =====
  function recordObservation(goal, signals, explicitAnswers) {
    const p = load();
    p.observations.push({
      ts: new Date().toISOString(),
      goal: String(goal || "").slice(0, 120),
      signals: (signals || []).slice(0, 12).map(s => ({
        signal_type: s.signal_type, description: String(s.description || "").slice(0, 160),
        related_variable: s.related_variable || "",
      })),
      answers: (explicitAnswers || []).slice(0, 20).map(a => ({ v: a.variable_name, a: String(a.answer || "").slice(0, 80) })),
    });
    if (p.observations.length > MAX_OBSERVATIONS) p.observations = p.observations.slice(-MAX_OBSERVATIONS);
    save(p);
    render();  // 刷新深层档案计数显示
  }

  // ===== L3 历史层：预测记录 + 结果回填 =====
  function recordPrediction(goal, problemType, prediction) {
    const p = load();
    p.predictions.push({
      id: "pr-" + Date.now() + "-" + Math.floor(Math.random() * 1000),
      ts: new Date().toISOString(),
      goal: String(goal || "").slice(0, 120),
      problem_type: problemType || "",
      probability: prediction?.baseline?.probability ?? 0,
      time_range: prediction?.baseline?.time_range || "",
      blockers: (prediction?.simulation?.key_blockers || []).slice(0, 3),
      sim_probability: prediction?.simulation?.probability ?? null,
      achieved: null,  // 待回填
    });
    if (p.predictions.length > MAX_PREDICTIONS) p.predictions = p.predictions.slice(-MAX_PREDICTIONS);
    save(p);
    render();  // 刷新预测历史显示
  }

  function setOutcome(pid, achieved) {
    const p = load();
    const pr = p.predictions.find(x => x.id === pid);
    if (!pr) return;
    pr.achieved = !!achieved;
    pr.outcome_ts = new Date().toISOString();
    save(p);
    render();
  }

  // 校准统计：系统预测 vs 实际达成
  function calibLine(p) {
    const done = p.predictions.filter(x => x.achieved !== null);
    if (!done.length) return "";
    const n = done.length;
    const predAvg = done.reduce((s, x) => s + (x.probability || 0), 0) / n;
    const actualRate = done.filter(x => x.achieved).length / n;
    const gap = predAvg - actualRate;
    const hint = gap > 0.15 ? "系统对你偏乐观" : gap < -0.15 ? "系统对你偏悲观" : "校准良好";
    return `<div style="padding:8px;background:#101828;border-radius:8px;margin-bottom:8px;font-size:12px">
      <b>校准统计</b>（${n} 次已回填）：平均预测 ${Math.round(predAvg*100)}% vs 实际达成率 ${Math.round(actualRate*100)}% ·
      <span style="color:${Math.abs(gap)>0.15?'var(--amber)':'var(--green)'}">${hint}（偏差 ${(gap*100).toFixed(0)}%）</span>
    </div>`;
  }

  // ===== L4 模式层：LLM 提炼综合画像 =====
  async function synthesize() {
    const p = load();
    if (p.observations.length < 1 && p.predictions.length < 1) {
      alert("先跑一次完整预测，积累观测与历史后再提炼");
      return;
    }
    const btn = $("pf-insight-btn");
    if (btn) { btn.disabled = true; btn.textContent = "提炼中…"; }
    try {
      const res = await fetch("/api/profile/insights", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          observations: p.observations,
          predictions: p.predictions,
          basic_profile: get().summary,
        }),
      });
      const out = await res.json();
      if (out.dry_run) { alert("dry-run 模式（未配置 API Key），无法提炼"); return; }
      p.insights = { ...out.insights, ts: new Date().toISOString() };
      save(p);
      render();
    } catch (e) {
      alert("提炼失败：" + e.message);
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = "🧬 提炼模式画像"; }
    }
  }

  function insightsHtml(ins) {
    let h = "";
    if (ins.calibration) h += `<div class="var-meta" style="margin-bottom:6px">📊 ${esc(ins.calibration)}</div>`;
    (ins.patterns || []).forEach(pt => {
      h += `<div class="lev" style="margin:6px 0">
        <b style="font-size:13px">🔁 ${esc(pt.pattern)}</b>
        ${pt.evidence ? `<div class="var-meta" style="font-size:11px">证据：${esc(pt.evidence)}</div>` : ""}
        ${pt.suggestion ? `<div style="font-size:12px;color:var(--accent)">预测校正：${esc(pt.suggestion)}</div>` : ""}
      </div>`;
    });
    if (ins.summary) h += `<div class="var-desc" style="margin-top:6px">${esc(ins.summary)}</div>`;
    return h;
  }

  window.PRISE = window.PRISE || {};
  window.PRISE.profile = { render, showTab, saveSelf, runAssessment, reset, get, pickImage, onImage, quickParse, recordObservation, recordPrediction, setOutcome, synthesize };
  document.addEventListener("DOMContentLoaded", render);
})();
