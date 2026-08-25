/**
 * PR.I.S.E. 用户档案模块
 * - 基本信息/背景/人格（自填 + 量表实测两种路径）
 * - localStorage 存档，后期可升级后端
 * - 人格量表：IPIP 大五简版（示例题库，可扩充）+ 荣格八维简版
 * 暴露：window.PRISE.profile.get() 供主流程作上下文
 */
(function () {
  const STORE_KEY = "prise.profile.v1";

  // ===== 档案数据结构 =====
  const DEFAULT_PROFILE = {
    basic: { name: "", age: "", gender: "", location: "", industry: "", status: "" },
    background: { education: "", experience: "", skills: "", resources: "" },
    personality: {
      bigFive: { O: null, C: null, E: null, A: null, N: null }, // 0-100
      jung: { Se: null, Si: null, Ne: null, Ni: null, Te: null, Ti: null, Fe: null, Fi: null }, // 0-100
      mbti: "", // 如 ENFP
      source: "", // self_report | tested
    },
    meta: { created_at: null, updated_at: null },
  };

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

  // ===== 人格量表题库（IPIP 大五简版，示例，可扩充完整 120/300 题）=====
  // reverse=true 表示反向计分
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

  // 荣格八维简版题库（示例，可扩充）
  const JUNG_ITEMS = [
    { id: 1, text: "我善于关注当下的细节与感官体验", func: "Se" },
    { id: 2, text: "我享受美食、美景等具体的感官刺激", func: "Se" },
    { id: 3, text: "我行动力强，活在当下", func: "Se" },
    { id: 4, text: "我重视过往经验与记忆", func: "Si" },
    { id: 5, text: "我能察觉身体内部细微的不适", func: "Si" },
    { id: 6, text: "我喜欢稳定、可预期的节奏", func: "Si" },
    { id: 7, text: "我常迸发新的想法与可能性", func: "Ne" },
    { id: 8, text: "我喜欢头脑风暴、跳跃性联想", func: "Ne" },
    { id: 9, text: "我看到事物之间的隐藏联系", func: "Ne" },
    { id: 10, text: "我常有强烈的预感或顿悟", func: "Ni" },
    { id: 11, text: "我倾向于从全局把握事物的本质", func: "Ni" },
    { id: 12, text: "我相信内在的象征与隐喻", func: "Ni" },
    { id: 13, text: "我善于用客观标准衡量效率", func: "Te" },
    { id: 14, text: "我倾向规划、组织、分配资源", func: "Te" },
    { id: 15, text: "我说话直接、就事论事", func: "Te" },
    { id: 16, text: "我善于进行内在的逻辑分析", func: "Ti" },
    { id: 17, text: "我喜欢探究事物的原理与定义", func: "Ti" },
    { id: 18, text: "我做决定前会反复推敲内在逻辑", func: "Ti" },
    { id: 19, text: "我重视人际和谐与他人情绪", func: "Fe" },
    { id: 20, text: "我善于体察并回应他人的需要", func: "Fe" },
    { id: 21, text: "我的决定常考虑群体氛围", func: "Fe" },
    { id: 22, text: "我有非常坚定的个人价值观", func: "Fi" },
    { id: 23, text: "我做决定时忠于内在的善恶感", func: "Fi" },
    { id: 24, text: "我深藏不露，情感内敛", func: "Fi" },
  ];

  // ===== localStorage 存取 =====
  function load() {
    try {
      const raw = localStorage.getItem(STORE_KEY);
      if (!raw) return structuredClone(DEFAULT_PROFILE);
      return Object.assign(structuredClone(DEFAULT_PROFILE), JSON.parse(raw));
    } catch (e) {
      return structuredClone(DEFAULT_PROFILE);
    }
  }
  function save(profile) {
    profile.meta.updated_at = new Date().toISOString();
    if (!profile.meta.created_at) profile.meta.created_at = profile.meta.updated_at;
    localStorage.setItem(STORE_KEY, JSON.stringify(profile));
  }

  function esc(s) { const d = document.createElement("div"); d.textContent = s || ""; return d.innerHTML; }

  // ===== 档案面板渲染（基本信息/背景/人格自填）=====
  function render() {
    const mount = document.getElementById("profile-mount");
    if (!mount) return;
    const p = load();
    const bf = p.personality.bigFive, jg = p.personality.jung;

    // 人格自填滑块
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
          <span class="var-meta" id="profile-status">${p.meta.updated_at ? "已建档 · "+p.personality.source : "未建档"}</span>
        </div>
        <div id="profile-body">
          <p class="var-meta" style="margin:8px 0">档案信息将作为预测上下文，让变量框架与环境估计更贴合你。数据仅存本地。</p>

          <div class="pf-section"><b>基本信息</b></div>
          <div class="row"><div><label>姓名/昵称</label><input id="pf-name" value="${esc(p.basic.name)}" placeholder="可选"></div>
          <div><label>年龄</label><input id="pf-age" value="${esc(p.basic.age)}" placeholder="如 24"></div></div>
          <div class="row"><div><label>性别</label><input id="pf-gender" value="${esc(p.basic.gender)}" placeholder="可选"></div>
          <div><label>所在地</label><input id="pf-location" value="${esc(p.basic.location)}" placeholder="如 深圳"></div></div>
          <div class="row"><div><label>行业</label><input id="pf-industry" value="${esc(p.basic.industry)}" placeholder="如 互联网"></div>
          <div><label>当前状态</label><input id="pf-status" value="${esc(p.basic.status)}" placeholder="如 应届求职"></div></div>

          <div class="pf-section"><b>背景</b></div>
          <div><label>教育</label><input id="pf-edu" value="${esc(p.background.education)}" placeholder="如 本科心理学"></div>
          <div><label>经历</label><input id="pf-exp" value="${esc(p.background.experience)}" placeholder="如 1年实习"></div>
          <div><label>核心技能</label><input id="pf-skills" value="${esc(p.background.skills)}" placeholder="如 SPSS、问卷设计"></div>
          <div><label>可调动资源</label><input id="pf-res" value="${esc(p.background.resources)}" placeholder="如 导师推荐、社群"></div>

          <div class="pf-section" style="display:flex;justify-content:space-between;align-items:center">
            <b>人格</b>
            <span class="var-meta">自填或下方量表实测</span>
          </div>
          <div class="pf-tabs">
            <button class="ghost pf-tab active" onclick="PRISE.profile.showTab('self')">自填</button>
            <button class="ghost pf-tab" onclick="PRISE.profile.runAssessment('bigfive')">实测大五(30题)</button>
            <button class="ghost pf-tab" onclick="PRISE.profile.runAssessment('jung')">实测八维(24题)</button>
          </div>
          <div id="pf-tab-self">
            ${bfSliders}
            <div class="pf-section" style="margin-top:10px"><b>荣格八维位置</b></div>
            ${jgSliders}
            <div style="margin-top:8px"><label>MBTI 类型（可选）</label><input id="pf-mbti" value="${esc(p.personality.mbti)}" placeholder="如 ENFP"></div>
          </div>
          <div id="pf-tab-test" class="hidden"></div>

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

  // 保存自填档案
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
    alert("档案已保存（本地）");
  }

  // ===== 人格量表实测 =====
  function runAssessment(type) {
    const items = type === "bigfive" ? BIG_FIVE_ITEMS : JUNG_ITEMS;
    const title = type === "bigfive" ? "大五人格量表（IPIP 简版·示例）" : "荣格八维量表（简版·示例）";
    const box = $("pf-tab-test");
    $("pf-tab-self").classList.add("hidden");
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
      // 计分
      const p = load();
      if (type === "bigfive") {
        BIG_FIVE_DIM.forEach(d => {
          const its = items.filter(x => x.dim === d.key);
          let sum = 0;
          its.forEach(x => {
            const a = answers[items.indexOf(x)];
            sum += x.reverse ? (6 - a) : a;
          });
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

  // 暴露给主流程：取档案作为预测上下文（精简摘要）
  function get() {
    const p = load();
    const bf = p.personality.bigFive;
    const jg = p.personality.jung;
    const bfStr = BIG_FIVE_DIM.map(d => `${d.key}=${bf[d.key] ?? "?"}`).join(" ");
    const jgStr = JUNG_FUNC.map(f => `${f.key}=${jg[f.key] ?? "?"}`).join(" ");
    return {
      basic: p.basic,
      background: p.background,
      personality: { bigFive: bf, jung: jg, mbti: p.personality.mbti, source: p.personality.source },
      summary: `基本信息：${p.basic.name||"匿名"}，${p.basic.age||"?"}岁，${p.basic.location||"?"}，${p.basic.industry||"?"}，${p.basic.status||"?"}；` +
        `背景：教育${p.background.education||"?"}，经历${p.background.experience||"?"}，技能${p.background.skills||"?"}；` +
        `大五(${p.personality.source||"未测"}): ${bfStr}；八维: ${jgStr}；MBTI: ${p.personality.mbti || "未填"}`,
    };
  }

  window.PRISE = window.PRISE || {};
  window.PRISE.profile = { render, showTab, saveSelf, runAssessment, reset, get };
  // 初始渲染
  document.addEventListener("DOMContentLoaded", render);
})();
