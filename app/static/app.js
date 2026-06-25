(() => {
  "use strict";

  const DEFAULT_SUGGESTIONS = [
    "anotei um gasto de 30 em alimentação",
    "quanto já gastei neste mês",
    "criar meta de 2000 para viagem",
    "me dê uma dica para economizar",
  ];

  const DEFAULT_TIPS = [
    "Aqui é um sandbox: registros manuais e locais, sem Open Finance.",
    "Observe qual categoria está puxando mais o seu mês antes de cortar tudo.",
    "Metas pequenas e com prazo são mais fáceis de manter.",
    "Se um gasto é recorrente, cadastre um plano para melhorar a previsão.",
  ];

  const OBJECTIVE_NAMES = {
    reserva: "Reserva tranquila",
    contas: "Fôlego nas contas",
    viagem: "Viagem planejada",
    compra: "Compra importante",
  };

  const CATEGORY_LABELS = {
    food: "alimentação", transport: "transporte", health: "saúde",
    entertainment: "lazer", bills: "contas", market: "mercado",
    housing: "moradia", education: "educação", savings: "poupança",
    investment: "investimentos", debt: "dívidas", travel: "viagens",
    pharmacy: "farmácia", clothing: "vestuário", beauty: "beleza",
    pets: "pets", subscriptions: "assinaturas", telecom: "telefone/internet",
    fuel: "combustível", maintenance: "manutenção", donations: "doações",
    gifts: "presentes", gym: "academia", insurance: "seguros",
    delivery: "delivery", kids: "filhos", electronics: "eletrônicos",
    parking: "estacionamento", taxes: "impostos", personal_care: "cuidados pessoais",
    snacks: "cafeteria/lanches", furniture: "móveis/decoração", gambling: "apostas",
    other: "outros", general: "geral",
  };

  const CATEGORY_EMOJIS = {
    food: "🍽️", transport: "🚌", health: "🩺", entertainment: "🎬",
    bills: "🧾", market: "🛒", housing: "🏠", education: "🎓",
    savings: "🐖", investment: "📈", debt: "💳", travel: "✈️",
    pharmacy: "💊", clothing: "👕", beauty: "💄", pets: "🐾",
    subscriptions: "🔁", telecom: "📶", fuel: "⛽", maintenance: "🔧",
    donations: "🤝", gifts: "🎁", gym: "🏋️", insurance: "🛡️",
    delivery: "🛵", kids: "🧒", electronics: "💻", parking: "🅿️",
    taxes: "🏛️", personal_care: "🧴", snacks: "☕", furniture: "🛋️",
    gambling: "🎲", other: "📦", general: "💠",
  };
  const catEmoji = (key) => CATEGORY_EMOJIS[key] || CATEGORY_EMOJIS.other;

  const INTENT_LABELS = {
    add_expense: "Despesa",
    add_income: "Receita",
    balance: "Saldo",
    last_expenses: "Histórico",
    financial_tip: "Dica",
    total_this_month: "Total do mês",
    set_budget: "Orçamento",
    plan_expense: "Plano de despesa",
    plan_income: "Plano de receita",
    add_goal: "Nova meta",
    remove_goal: "Remover meta",
    list_goals: "Listar metas",
    contribute_goal: "Aporte em meta",
    predict_spending_month: "Previsão de gastos",
    planner_overview: "Planejamento",
    explain_stack: "Sobre a IA",
    simulate_scenario: "Simulação",
    undo_last: "Desfazer",
    invert_last: "Inverter",
    show_alerts: "Alertas",
    show_profile: "Perfil",
    explain_forecast: "Explicar previsão",
    help: "Ajuda",
    unknown: "Não entendi",
  };

  const $ = (id) => document.getElementById(id);
  const q = (sel, root = document) => [...root.querySelectorAll(sel)];
  const n = (v, fb = 0) => { const p = Number(v); return Number.isFinite(p) ? p : fb; };
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

  const escHtml = (s) => String(s ?? "").replace(/[&<>"']/g, c =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c] || c));

  const fmtCurrency = (v) =>
    Number.isFinite(Number(v))
      ? Number(v).toLocaleString("pt-BR", { style: "currency", currency: "BRL" })
      : "R$ 0,00";

  const fmtDate = (d) => {
    const date = d ? new Date(d) : null;
    return date && Number.isFinite(date.getTime())
      ? date.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit", year: "numeric" })
      : "Sem data";
  };

  const fmtTime = (d) => {
    const date = d ? new Date(d) : null;
    if (!date || Number.isNaN(date.getTime())) return "agora";
    const now = new Date();
    if (date.toDateString() === now.toDateString())
      return `hoje ${date.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}`;
    return `${date.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" })} ${date.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}`;
  };

  const fmtRelative = (d) => {
    const date = d ? new Date(d) : null;
    if (!date || Number.isNaN(date.getTime())) return "—";
    const diffMs = Date.now() - date.getTime();
    const mins = Math.round(diffMs / 60000);
    if (mins < 1) return "agora";
    if (mins < 60) return `há ${mins} min`;
    const hours = Math.round(mins / 60);
    if (hours < 24) return `há ${hours} h`;
    const days = Math.round(hours / 24);
    if (days === 1) return "ontem";
    if (days < 7) return `há ${days} dias`;
    if (days < 30) return `há ${Math.round(days / 7)} sem.`;
    return date.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" });
  };

  const todayIso = () => {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  };

  const humanCat = (c) => CATEGORY_LABELS[String(c || "").trim()] || "geral";

  const normalizeText = (v) =>
    String(v || "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();

  // ====== API ======
  class Api {
    constructor() {
      this.csrf = window.__VALORIA_CSRF__ || "";
      const hint = String(window.__VALORIA_API_BASE__ || document.querySelector("meta[name='api-base']")?.content || "").trim().replace(/\/+$/, "");
      this.base = hint || (location.protocol === "file:" ? "http://127.0.0.1:5005" : "");
    }

    url(p) {
      const s = String(p || "").trim();
      if (!s) return this.base || "/";
      if (/^[a-z][a-z\d+\-.]*:/i.test(s)) return s;
      return this.base ? `${this.base}${s.startsWith("/") ? s : `/${s}`}` : s;
    }

    async req(path, opts = {}) {
      const url = this.url(path);
      const headers = new Headers(opts.headers || {});
      if (this.csrf) headers.set("X-CSRFToken", this.csrf);
      if (opts.body && !(opts.body instanceof FormData) && !headers.has("Content-Type"))
        headers.set("Content-Type", "application/json");

      let res;
      try { res = await fetch(url, { credentials: "same-origin", method: "GET", ...opts, headers }); }
      catch { throw new Error("Sem conexão com o servidor."); }

      if (opts.blob) {
        if (!res.ok) throw new Error("Erro ao carregar áudio.");
        return res.blob();
      }

      let data = {};
      try { data = await res.json(); } catch { data = {}; }

      if (!res.ok && opts.allowErr) return { ok: false, ...data, http_status: res.status };
      if (!res.ok) throw new Error(data?.details || data?.error || "Ação não concluída.");
      return data;
    }

    summary() { return this.req("/api/summary"); }
    planner(m = 1) { return this.req(`/api/planner?months=${m}`); }
    goals() { return this.req("/api/goals"); }
    createGoal(d) { return this.req("/api/goals", { method: "POST", body: JSON.stringify(d) }); }
    deleteGoal(id) { return this.req(`/api/goals/${encodeURIComponent(id)}`, { method: "DELETE" }); }
    tips() { return this.req("/api/tips"); }
    logs(lim = 20) { return this.req(`/api/logs?limit=${lim}`); }
    transactions(lim = 20) { return this.req(`/api/transactions/recent?limit=${lim}`); }
    text(t) { return this.req("/api/text", { method: "POST", body: JSON.stringify({ text: t }) }); }
    audio(blob) {
      const fd = new FormData();
      fd.append("audio", blob, "command.webm");
      return this.req("/api/audio", { method: "POST", body: fd, allowErr: true });
    }
    ttsBlob(p) { return this.req(p, { blob: true }); }

    // Envia evento de UI para o console do backend (não bloqueia o fluxo).
    logEvent(category, message, payload) {
      if (!category || !message) return;
      const body = JSON.stringify({ category, message, payload: payload || null });
      const url = this.url("/api/ui/event");
      try {
        if (typeof navigator !== "undefined" && navigator.sendBeacon) {
          const blob = new Blob([body], { type: "application/json" });
          if (navigator.sendBeacon(url, blob)) return;
        }
      } catch {}
      try {
        fetch(url, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body,
          keepalive: true,
          credentials: "same-origin",
        }).catch(() => {});
      } catch {}
    }
  }

  // ====== STATE ======
  const api = new Api();
  const initial = window.__VALORIA_INITIAL_STATE__ || {};

  const state = {
    summary: initial.summary || {},
    planner: initial.planner || {},
    goals: [],
    tips: [],
    logs: [],
    transactions: [],
    screen: "inicio",
    theme: "light",
    chatOpen: window.innerWidth > 1024,
    loading: false,
    suggestions: DEFAULT_SUGGESTIONS.slice(),
    voice: {
      supported: Boolean(navigator.mediaDevices?.getUserMedia && (window.AudioContext || window.webkitAudioContext || window.MediaRecorder)),
      recording: false,
      submitting: false,
      mode: "",
      stream: null,
      recorder: null,
      chunks: [],
      ctx: null,
      source: null,
      processor: null,
      pcm: [],
      rate: 16000,
      timer: 0,
    },
    audio: { el: null, url: "" },
    onboarding: null,
    lastInteraction: null,
  };

  // ====== STORAGE ======
  const store = {
    get(k, fb) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : fb; } catch { return fb; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} },
  };

  // ====== ELEMENTS ======
  const el = {
    app: $("app"),
    sidebar: $("sidebar"),
    menuToggle: $("menu-toggle"),
    overlay: $("overlay"),
    pageTitle: $("page-title"),
    pageEyebrow: $("page-eyebrow"),
    sidebarStatusText: $("sidebar-status-text"),
    sidebarAiScore: $("sidebar-ai-score"),
    sidebarAiPersona: $("sidebar-ai-persona"),
    sidebarAiLast: $("sidebar-ai-last"),
    agentKpiForecast: $("agent-kpi-forecast"),
    agentKpiForecastMeta: $("agent-kpi-forecast-meta"),
    agentKpiSpent: $("agent-kpi-spent"),
    agentKpiSpentMeta: $("agent-kpi-spent-meta"),
    agentKpiAlerts: $("agent-kpi-alerts"),
    agentKpiAlertsMeta: $("agent-kpi-alerts-meta"),
    agentKpiTips: $("agent-kpi-tips"),
    agentKpiConf: $("agent-kpi-conf"),
    agentKpiGoals: $("agent-kpi-goals"),
    agentKpiGoalsMeta: $("agent-kpi-goals-meta"),
    agentPersonaDetailBadge: $("agent-persona-detail-badge"),
    agentPersonaDetailName: $("agent-persona-detail-name"),
    agentPersonaDetailConf: $("agent-persona-detail-conf"),
    agentPersonaDetailSummary: $("agent-persona-detail-summary"),
    agentPersonaDetailReasons: $("agent-persona-detail-reasons"),
    agentPersonaBench: $("agent-persona-bench"),
    agentMetaCoverage: $("agent-meta-coverage"),
    agentMetaSignals: $("agent-meta-signals"),
    refreshBtn: $("refresh-btn"),
    themeToggle: $("theme-toggle"),
    themeIcon: $("theme-icon"),
    themeLabel: $("theme-label"),
    chatPanel: $("chat-panel"),
    chatToggle: $("chat-toggle"),
    chatClose: $("chat-close"),
    chatMsgs: $("chat-messages"),
    chatForm: $("chat-form"),
    chatInput: $("chat-input"),
    chatSuggestions: $("chat-suggestions"),
    chatStatus: $("chat-status"),
    chatStatusText: $("chat-status-text"),
    chatAvatar: $("chat-avatar"),
    backToTop: $("back-to-top"),
    aporteModal: $("aporte-modal"),
    aporteBackdrop: $("aporte-backdrop"),
    aporteClose: $("aporte-close"),
    aporteForm: $("aporte-form"),
    aporteAmount: $("aporte-amount"),
    aporteTargetName: $("aporte-target-name"),
    aporteSubmit: $("aporte-submit"),
    voiceBtn: $("voice-btn"),
    ttsStopBtn: $("tts-stop-btn"),
    sendBtn: $("send-btn"),
    chatBadge: $("chat-badge"),
    mobileChatBtn: $("mobile-chat-btn"),
    statBalance: $("stat-balance"),
    statIncome: $("stat-income"),
    statExpense: $("stat-expense"),
    homeChart: $("home-chart"),
    homeChartNote: $("home-chart-note"),
    homeActivity: $("home-activity"),
    homeForecast: $("home-forecast"),
    homeTopCats: $("home-top-cats"),
    homeTopCatsCount: $("home-top-cats-count"),
    agentPersona: $("agent-persona"),
    agentPersonaConf: $("agent-persona-conf"),
    agentPersonaSummary: $("agent-persona-summary"),
    agentPersonaReasons: $("agent-persona-reasons"),
    agentScoreHero: $("agent-score-hero"),
    agentLast: $("agent-last"),
    agentLastTime: $("agent-last-time"),
    agentGaugeFg: $("agent-gauge-fg"),
    agentGaugeValue: $("agent-gauge-value"),
    agentScoreNote: $("agent-score-note"),
    agentForecastValue: $("agent-forecast-value"),
    agentForecastMethod: $("agent-forecast-method"),
    agentForecastConf: $("agent-forecast-conf"),
    agentForecastConfText: $("agent-forecast-conf-text"),
    agentForecastComponents: $("agent-forecast-components"),
    agentForecastProgressPct: $("agent-forecast-progress-pct"),
    agentForecastProgressFill: $("agent-forecast-progress-fill"),
    agentForecastSpent: $("agent-forecast-spent"),
    agentForecastRemaining: $("agent-forecast-remaining"),
    agentForecastPace: $("agent-forecast-pace"),
    agentForecastBalance: $("agent-forecast-balance"),
    agentForecastBalanceNote: $("agent-forecast-balance-note"),
    agentForecastCoverage: $("agent-forecast-coverage"),
    agentSignals: $("agent-signals"),
    agentAlerts: $("agent-alerts"),
    agentAlertsCount: $("agent-alerts-count"),
    agentTips: $("agent-tips"),
    agentLastBox: $("agent-last-box"),
    agentInsights: $("agent-insights"),
    goalsList: $("goals-list"),
    goalsHeroStats: $("goals-hero-stats"),
    goalsCount: $("goals-count"),
    goalsSaved: $("goals-saved"),
    goalsAvg: $("goals-avg"),
    heroChatBtn: $("hero-chat-btn"),
    tipsList: $("tips-list"),
    goalModal: $("goal-modal"),
    goalBackdrop: $("goal-backdrop"),
    goalClose: $("goal-close"),
    goalForm: $("goal-form"),
    goalName: $("goal-name"),
    goalTarget: $("goal-target"),
    goalDate: $("goal-date"),
    goalPreview: $("goal-preview"),
    goalSubmit: $("goal-submit"),
    confirmModal: $("confirm-modal"),
    confirmBackdrop: $("confirm-backdrop"),
    confirmTitle: $("confirm-title"),
    confirmMessage: $("confirm-message"),
    confirmOk: $("confirm-ok"),
    confirmCancel: $("confirm-cancel"),
    onboardingModal: $("onboarding-modal"),
    onboardStepLabel: $("onboard-step-label"),
    onboardProgress: $("onboard-progress"),
    onboardGoalName: $("onboard-goal-name"),
    onboardTarget: $("onboard-target"),
    onboardDate: $("onboard-date"),
    onboardPreview: $("onboard-preview"),
    onboardError: $("onboard-error"),
    onboardBack: $("onboard-back"),
    onboardNext: $("onboard-next"),
    toastStack: $("toast-stack"),
    srLive: $("sr-live"),
  };

  // ====== TOASTS ======
  function toast(msg, type = "info") {
    if (!el.toastStack) return;
    const div = document.createElement("div");
    div.className = `toast toast-${type}`;
    div.textContent = msg;
    el.toastStack.appendChild(div);
    setTimeout(() => {
      div.classList.add("is-out");
      setTimeout(() => div.remove(), 260);
    }, 3200);
  }

  function announce(msg) { if (el.srLive) el.srLive.textContent = msg; }

  // ====== THEME ======
  function applyTheme(t, persist = true) {
    state.theme = t === "dark" ? "dark" : "light";
    document.documentElement.dataset.theme = state.theme;
    if (el.themeLabel) el.themeLabel.textContent = state.theme === "dark" ? "Modo claro" : "Modo escuro";
    if (el.themeIcon) {
      el.themeIcon.innerHTML = state.theme === "dark"
        ? '<circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="M4.9 4.9l1.4 1.4"/><path d="M17.7 17.7l1.4 1.4"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="M4.9 19.1l1.4-1.4"/><path d="M17.7 6.3l1.4-1.4"/>'
        : '<path d="M21 12.8A9 9 0 1111.2 3a7 7 0 009.8 9.8z"/>';
    }
    if (persist) store.set("valoria.theme", state.theme);
  }

  // ====== NAVIGATION ======
  function switchScreen(name) {
    const valid = ["inicio", "agente", "metas", "aprender", "ajuda"];
    const target = valid.includes(name) ? name : "inicio";
    const previous = state.screen;
    state.screen = target;
    store.set("valoria.screen", target);

    if (previous !== target) {
      const titles = { inicio: "Início", agente: "Painel IA", metas: "Metas", aprender: "Aprender", ajuda: "Ajuda" };
      api.logEvent("USUARIO", `Troca de aba: ${titles[target] || target}`, {
        de: previous || "—",
        para: target,
      });
    }

    q(".screen").forEach(s => s.classList.toggle("is-active", s.dataset.screen === target));
    q("[data-screen]", el.sidebar).forEach(b => b.classList.toggle("is-active", b.dataset.screen === target));
    q(".mobile-nav-btn[data-screen]").forEach(b => b.classList.toggle("is-active", b.dataset.screen === target));

    const titles = { inicio: "Início", agente: "Painel IA", metas: "Metas", aprender: "Educação financeira", ajuda: "Ajuda" };
    const eyebrows = { inicio: "Workspace", agente: "Inteligência", metas: "Workspace", aprender: "Inteligência", ajuda: "Suporte" };
    if (el.pageTitle) el.pageTitle.textContent = titles[target] || "Início";
    if (el.pageEyebrow) el.pageEyebrow.textContent = eyebrows[target] || "Workspace";

    closeSidebar();
    if (window.innerWidth <= 1024 && state.chatOpen) toggleChat(false);
    window.scrollTo({ top: 0, behavior: "smooth" });
    if (typeof updateBackToTop === "function") setTimeout(updateBackToTop, 100);
  }

  function openSidebar() {
    el.sidebar?.classList.add("is-open");
    if (el.overlay) el.overlay.hidden = false;
  }

  function closeSidebar() {
    el.sidebar?.classList.remove("is-open");
    if (el.overlay) el.overlay.hidden = true;
  }

  function toggleChat(open) {
    const shouldOpen = open !== undefined ? open : !state.chatOpen;
    state.chatOpen = shouldOpen;
    el.app?.classList.toggle("chat-open", shouldOpen);
    el.chatPanel?.classList.toggle("is-open", shouldOpen);
    el.mobileChatBtn?.classList.toggle("is-active", shouldOpen);

    if (shouldOpen) {
      q(".mobile-nav-btn[data-screen]").forEach(b => b.classList.remove("is-active"));
      setTimeout(() => scrollChat(), 100);
      if (el.chatBadge) el.chatBadge.hidden = true;
    }
  }

  // ====== CHAT ======
  function scrollChat() {
    if (el.chatMsgs) el.chatMsgs.scrollTop = el.chatMsgs.scrollHeight;
  }

  function formatBotReply(raw) {
    const text = String(raw || "").trim();
    if (!text) return '<p>—</p>';

    const lines = text.split("\n");
    const numbered = /^\d+\.\s/;
    const bullet  = /^•\s/;
    const header = [];
    const items = [];
    const bulletItems = [];

    for (const line of lines) {
      const t = line.trim();
      if (!t) continue;
      if (numbered.test(t)) items.push(t);
      else if (bullet.test(t)) bulletItems.push(t);
      else header.push(t);
    }

    // ── Numbered list (3+ items) → styled <ol> with label/detail split ──
    if (items.length >= 2) {
      let h = "";
      if (header.length) h = `<p class="reply-header">${formatInline(header.join(" "))}</p>`;
      h += '<ol class="reply-list">';
      for (const item of items) {
        const content = item.replace(/^\d+\.\s*/, "");
        const dashIdx = content.indexOf(" — ");
        if (dashIdx > 0) {
          const label = content.substring(0, dashIdx);
          const detail = content.substring(dashIdx + 3);
          const exMatch = detail.match(/^(ex\.:?\s*)("?.+"?|'.+')$/i);
          if (exMatch) {
            h += `<li><strong>${escHtml(label)}</strong><span class="reply-example">${escHtml(exMatch[1])}${escHtml(exMatch[2])}</span></li>`;
          } else {
            h += `<li><strong>${escHtml(label)}</strong><span class="reply-detail">${formatInline(detail)}</span></li>`;
          }
        } else {
          h += `<li>${formatInline(content)}</li>`;
        }
      }
      h += "</ol>";
      return h;
    }

    // ── Bullet list (• items) → styled suggestion list ──
    if (bulletItems.length >= 1) {
      let h = "";
      if (header.length) h = `<p class="reply-header">${formatInline(header.join(" "))}</p>`;
      h += '<ul class="reply-bullets reply-bullets-suggest">';
      for (const bi of bulletItems) {
        const content = bi.replace(/^•\s*/, "");
        // "Label — ex.: "command"" format
        const dashIdx = content.indexOf(" — ");
        if (dashIdx > 0) {
          const label = content.substring(0, dashIdx);
          const detail = content.substring(dashIdx + 3);
          h += `<li><strong>${escHtml(label)}</strong><span class="reply-detail">${formatInline(detail)}</span></li>`;
        } else {
          h += `<li>${formatInline(content)}</li>`;
        }
      }
      h += "</ul>";
      return h;
    }

    // ── "Label: Value" lines → section cards ──
    const labeledLines = lines.filter(l => /^[A-ZÀ-Ú].{1,38}:\s/.test(l.trim()));
    if (labeledLines.length >= 3 && labeledLines.length === lines.filter(l => l.trim()).length) {
      let h = '<div class="reply-sections">';
      for (const line of lines) {
        const t = line.trim();
        if (!t) continue;
        const ci = t.indexOf(": ");
        if (ci > 0 && ci < 40) {
          h += `<div class="reply-section"><strong>${escHtml(t.substring(0, ci))}</strong><span>${formatInline(t.substring(ci + 2))}</span></div>`;
        } else {
          h += `<div class="reply-section"><span>${formatInline(t)}</span></div>`;
        }
      }
      h += "</div>";
      return h;
    }

    // ── Pipe-separated sections ──
    if (text.includes(" | ") && !text.includes("\n")) {
      const segs = text.split(" | ");
      if (segs.length >= 3) {
        let h = '<div class="reply-sections">';
        for (const seg of segs) {
          const ci = seg.indexOf(":");
          if (ci > 0 && ci < 40) {
            h += `<div class="reply-section"><strong>${escHtml(seg.substring(0, ci))}</strong><span>${escHtml(seg.substring(ci + 1).trim())}</span></div>`;
          } else {
            h += `<div class="reply-section"><span>${escHtml(seg.trim())}</span></div>`;
          }
        }
        h += "</div>";
        return h;
      }
    }

    // ── Semicolon-separated inline list ──
    if (text.includes("; ") && !text.includes("\n")) {
      const parts = text.split("; ");
      const firstSentenceEnd = parts[0].lastIndexOf(": ");
      if (firstSentenceEnd > 0 && parts.length >= 3) {
        const intro = parts[0].substring(0, firstSentenceEnd + 1);
        const firstItem = parts[0].substring(firstSentenceEnd + 2);
        let h = `<p class="reply-header">${formatInline(intro)}</p><ul class="reply-bullets">`;
        h += `<li>${formatInline(firstItem)}</li>`;
        for (let i = 1; i < parts.length; i++) h += `<li>${formatInline(parts[i])}</li>`;
        h += "</ul>";
        return h;
      }
    }

    // ── Plain prose / multi-paragraph ──
    let safe = formatInline(text);
    safe = safe.replace(/\n\n+/g, '</p><p>');
    safe = safe.replace(/\n/g, '<br>');
    return `<p>${safe}</p>`;
  }

  function formatInline(s) {
    let h = escHtml(s);
    h = h.replace(/(R\$\s?[\d.,]+)/g, '<span class="reply-money">$1</span>');
    h = h.replace(/(\d+[.,]\d+%)/g, '<span class="reply-pct">$1</span>');
    h = h.replace(/\b(\d+\/100)\b/g, '<span class="reply-pct">$1</span>');
    return h;
  }

  function addMsg(text, type = "bot") {
    if (!el.chatMsgs) return null;
    const div = document.createElement("div");
    div.className = `msg msg-${type}`;
    const content = type === "bot" ? formatBotReply(text) : `<p>${escHtml(text)}</p>`;
    const sender = type === "bot" ? `<span class="msg-sender">Valor.ia</span>` : "";

    div.innerHTML = `${sender}<div class="msg-bubble">${content}</div><span class="msg-time">${escHtml(fmtTime(new Date()))}</span>`;
    removeTyping();
    el.chatMsgs.appendChild(div);
    scrollChat();

    if (type === "bot" && !state.chatOpen) {
      if (el.chatBadge) { el.chatBadge.hidden = false; el.chatBadge.textContent = "!"; }
    }
    return div;
  }

  function showTyping() {
    if (!el.chatMsgs || el.chatMsgs.querySelector(".msg-typing")) return;
    const div = document.createElement("div");
    div.className = "msg msg-bot msg-typing";
    div.innerHTML = '<span class="msg-sender">Valor.ia</span><div class="msg-bubble"><span class="typing-dot"></span><span class="typing-dot"></span><span class="typing-dot"></span></div>';
    el.chatMsgs.appendChild(div);
    scrollChat();
    el.chatAvatar?.classList.add("is-thinking");
  }

  function removeTyping() {
    el.chatMsgs?.querySelector(".msg-typing")?.remove();
    el.chatAvatar?.classList.remove("is-thinking");
  }

  function setChatStatus(text, kind = "idle") {
    if (el.chatStatusText) el.chatStatusText.textContent = text;
    if (el.chatStatus) {
      el.chatStatus.classList.toggle("is-busy", kind === "busy");
      el.chatStatus.classList.toggle("is-error", kind === "error");
    }
  }

  function renderSuggestions() {
    if (!el.chatSuggestions) return;
    const items = state.suggestions.length ? state.suggestions : DEFAULT_SUGGESTIONS;
    el.chatSuggestions.innerHTML = items.slice(0, 4).map(s =>
      `<button type="button" class="suggestion-chip" data-suggestion="${escHtml(s)}">${escHtml(s)}</button>`
    ).join("");
  }

  // ====== GOAL HELPERS ======
  function normalizeGoal(g) {
    const target = n(g?.target_amount ?? g?.targetAmount);
    const current = n(g?.current_amount ?? g?.currentAmount);
    const pct = Number.isFinite(Number(g?.percent)) ? n(g.percent) : target > 0 ? (current / target) * 100 : 0;
    return {
      id: g?.id ?? `g-${Math.random().toString(36).slice(2, 8)}`,
      name: String(g?.name || "Meta"),
      target, current,
      remaining: Math.max(0, target - current),
      percent: clamp(pct, 0, 100),
      monthly: n(g?.monthly_needed ?? g?.monthlyNeeded),
      date: g?.target_date || g?.targetDate || "",
    };
  }

  function normalizeGoals(arr) { return Array.isArray(arr) ? arr.map(normalizeGoal) : []; }

  // ====== RENDER: DASHBOARD ======
  function renderStats() {
    if (el.statBalance) el.statBalance.textContent = fmtCurrency(state.summary?.balance);
    if (el.statIncome) el.statIncome.textContent = fmtCurrency(state.summary?.income_month);
    if (el.statExpense) el.statExpense.textContent = fmtCurrency(state.summary?.expense_month);
  }

  function renderHomeChart() {
    if (!el.homeChart) return;
    const income = n(state.summary?.income_month);
    const expense = n(state.summary?.expense_month);
    const forecast = n(state.summary?.prediction_expense_month);
    const max = Math.max(income, expense, forecast, 1);

    if (income === 0 && expense === 0) {
      el.homeChart.innerHTML = '<p class="empty-msg">Registre entradas e saídas para ver o gráfico.</p>';
      if (el.homeChartNote) el.homeChartNote.textContent = "";
      return;
    }

    const rows = [
      { label: "Entradas", value: income, fill: "green", w: clamp((income / max) * 100, 2, 100) },
      { label: "Saídas", value: expense, fill: "amber", w: clamp((expense / max) * 100, 2, 100) },
      { label: "Previsão", value: forecast, fill: "blue", w: clamp((forecast / max) * 100, 2, 100) },
    ];

    el.homeChart.innerHTML = rows.map(r => `
      <div class="bar-item bar-item-${r.fill}">
        <div class="bar-item-top">
          <span class="bar-item-label">${escHtml(r.label)}</span>
          <span class="bar-item-value">${escHtml(fmtCurrency(r.value))}</span>
        </div>
        <div class="bar-track"><div class="bar-fill bar-fill-${r.fill}" style="width:${r.w}%"></div></div>
      </div>
    `).join("");

    if (el.homeChartNote) {
      const pct = income > 0 ? Math.round((expense / income) * 100) : 0;
      el.homeChartNote.textContent = income > 0 ? `${pct}% das entradas já foram usadas.` : "";
    }
  }

  function renderActivity() {
    if (!el.homeActivity) return;
    const entries = buildDiaryEntries().slice(0, 5);
    if (!entries.length) {
      el.homeActivity.innerHTML = '<p class="empty-msg">Sem atividade ainda. Use o chat para registrar algo.</p>';
      return;
    }
    el.homeActivity.innerHTML = entries.map(e => `
      <article class="activity-item">
        <div class="activity-head">
          <strong>${escHtml(e.title)}</strong>
          <span class="activity-time">${escHtml(e.time)}</span>
        </div>
        <p class="activity-body">${escHtml(e.body)}</p>
      </article>
    `).join("");
  }

  function buildDiaryEntries() {
    if (Array.isArray(state.logs) && state.logs.length) {
      return state.logs.map(log => {
        const meta = log?.slots && typeof log.slots === "object" ? log.slots : {};
        const slots = meta?.slots && typeof meta.slots === "object" ? meta.slots : meta;
        const amount = n(slots?.amount);
        const cat = humanCat(slots?.category);
        const gn = String(slots?.goal_name || slots?.goalName || "meta").trim();
        let title = log?.raw_text ? `"${String(log.raw_text).trim()}"` : "Atualização registrada";

        if (log?.intent === "add_expense" && amount > 0) title = `Gasto de ${fmtCurrency(amount)} em ${cat}`;
        if (log?.intent === "add_income" && amount > 0) title = `Entrada de ${fmtCurrency(amount)}`;
        if (log?.intent === "add_goal" && amount > 0) title = `Meta "${gn}" criada`;
        if (log?.intent === "contribute_goal" && amount > 0) title = `${fmtCurrency(amount)} na meta "${gn}"`;
        if (log?.intent === "balance") title = "Consulta de saldo";
        if (log?.intent === "financial_tip") title = "Dica financeira";

        const reply = String(log?.reply || "").replace(/\s+/g, " ").trim();
        const body = reply.length > 120 ? reply.slice(0, 117) + "..." : reply || "Concluído.";

        return { title, body, time: fmtTime(log?.ts) };
      });
    }

    if (Array.isArray(state.transactions) && state.transactions.length) {
      return state.transactions.map(tx => ({
        title: tx.kind === "expense" ? `Gasto de ${fmtCurrency(tx.amount)} em ${humanCat(tx.category)}` : `Entrada de ${fmtCurrency(tx.amount)}`,
        body: "Movimentação registrada.",
        time: fmtTime(tx.ts),
      }));
    }

    return [];
  }

  // ====== RENDER: HOME EXTRAS ======
  function renderHomeExtras() {
    if (el.homeForecast) el.homeForecast.textContent = fmtCurrency(state.summary?.prediction_expense_month);

    if (!el.homeTopCats) return;

    const breakdownSrc = Array.isArray(state.summary?.category_breakdown_month)
      ? state.summary.category_breakdown_month
      : [];

    let cats = breakdownSrc
      .map(it => ({
        cat: it.category,
        amount: n(it.total),
        count: n(it.count),
        avg: n(it.avg),
        max: n(it.max_amount),
        last: it.last_ts || null,
        prev: n(it.prev_total),
        delta: it.delta_pct === null || it.delta_pct === undefined ? null : Number(it.delta_pct),
        share: n(it.share),
      }))
      .filter(x => x.amount > 0);

    // Fallback to legacy by_category_month if breakdown is missing
    if (!cats.length) {
      const legacy = Array.isArray(state.summary?.by_category_month) ? state.summary.by_category_month : [];
      cats = legacy
        .map(([c, a]) => ({ cat: c, amount: n(a), count: 0, avg: 0, max: 0, last: null, prev: 0, delta: null, share: 0 }))
        .filter(x => x.amount > 0);
    }

    if (!cats.length) {
      el.homeTopCats.innerHTML = '<p class="empty-msg">Registre gastos para ver onde o dinheiro está indo.</p>';
      if (el.homeTopCatsCount) el.homeTopCatsCount.textContent = "0";
      return;
    }

    const total = cats.reduce((s, x) => s + x.amount, 0);
    const totalCount = cats.reduce((s, x) => s + (x.count || 0), 0);
    const top = cats.slice(0, 4);
    const max = Math.max(...top.map(x => x.amount), 1);
    const rest = cats.slice(4);
    const restAmount = rest.reduce((s, x) => s + x.amount, 0);
    const lead = top[0];

    if (el.homeTopCatsCount) {
      el.homeTopCatsCount.textContent = `${cats.length} ${cats.length === 1 ? "categoria" : "categorias"}`;
    }

    const renderDelta = (delta) => {
      if (delta === null || delta === undefined || !Number.isFinite(delta)) {
        return `<span class="home-top-cat-delta home-top-cat-delta-neutral" title="Sem dados do mês anterior">novo</span>`;
      }
      const abs = Math.abs(delta);
      const rounded = abs >= 100 ? Math.round(abs) : Math.round(abs * 10) / 10;
      if (abs < 1) {
        return `<span class="home-top-cat-delta home-top-cat-delta-flat" title="Estável vs mês anterior">≈ 0%</span>`;
      }
      const cls = delta > 0 ? "home-top-cat-delta-up" : "home-top-cat-delta-down";
      const arrow = delta > 0 ? "▲" : "▼";
      const tooltip = delta > 0 ? "Aumentou vs mês anterior" : "Diminuiu vs mês anterior";
      return `<span class="home-top-cat-delta ${cls}" title="${tooltip}">${arrow} ${rounded}%</span>`;
    };

    const rowsHtml = top.map((x, idx) => {
      const sharePct = x.share || (total > 0 ? Math.round((x.amount / total) * 100) : 0);
      const shareLabel = sharePct >= 10 ? Math.round(sharePct) : Math.round(sharePct * 10) / 10;
      const barWidth = clamp((x.amount / max) * 100, 4, 100);
      const metaParts = [];
      if (x.count > 0) {
        metaParts.push(`<span title="Lançamentos no mês">${x.count}× ${x.count === 1 ? "lançamento" : "lançamentos"}</span>`);
      }
      if (x.avg > 0) {
        metaParts.push(`<span title="Ticket médio">média ${escHtml(fmtCurrency(x.avg))}</span>`);
      }
      if (x.last) {
        metaParts.push(`<span title="Último lançamento">${escHtml(fmtRelative(x.last))}</span>`);
      }
      const metaHtml = metaParts.length
        ? `<div class="home-top-cat-meta">${metaParts.join('<span class="home-top-cat-sep">·</span>')}</div>`
        : "";

      return `
        <div class="home-top-cat-row" data-rank="${idx + 1}">
          <div class="home-top-cat-line">
            <span class="home-top-cat-rank">${idx + 1}</span>
            <span class="home-top-cat-icon" aria-hidden="true">${catEmoji(x.cat)}</span>
            <span class="home-top-cat-name">${escHtml(humanCat(x.cat))}</span>
            ${renderDelta(x.delta)}
            <span class="home-top-cat-val">
              ${escHtml(fmtCurrency(x.amount))}
              <small>${shareLabel}%</small>
            </span>
          </div>
          <div class="home-top-cat-bar"><span style="width:${barWidth}%"></span></div>
          ${metaHtml}
        </div>`;
    }).join("");

    const leadShare = lead && total > 0 ? Math.round((lead.amount / total) * 100) : 0;
    const footerBits = [];
    footerBits.push(`<span><strong>${escHtml(fmtCurrency(total))}</strong> no mês</span>`);
    if (totalCount > 0) {
      footerBits.push(`<span>${totalCount} ${totalCount === 1 ? "lançamento" : "lançamentos"}</span>`);
    }
    if (lead) {
      footerBits.push(`<span><strong>${escHtml(humanCat(lead.cat))}</strong> lidera com ${leadShare}%</span>`);
    }
    if (rest.length > 0) {
      footerBits.push(`<span>+ ${rest.length} ${rest.length === 1 ? "outra" : "outras"} (${escHtml(fmtCurrency(restAmount))})</span>`);
    }
    const footerHtml = `<div class="home-top-cat-footer">${footerBits.join('<span class="home-top-cat-sep">·</span>')}</div>`;

    el.homeTopCats.innerHTML = rowsHtml + footerHtml;
  }

  // ====== RENDER: AGENTE ======
  const SIGNAL_LABELS = {
    savings_rate: { label: "Taxa de poupança", hint: "Quanto sobra da renda" },
    discretionary_ratio: { label: "Gastos variáveis", hint: "Lazer, viagens, supérfluos" },
    fixed_ratio: { label: "Custos fixos", hint: "Moradia, contas, educação" },
    debt_ratio: { label: "Pressão de dívidas", hint: "% do gasto com dívida" },
    volatility: { label: "Volatilidade", hint: "Variação dos gastos diários" },
    budget_adherence: { label: "Aderência ao orçamento", hint: "Você está dentro do plano?" },
  };

  function fmtPctSigned(v) {
    if (v === null || v === undefined || !Number.isFinite(Number(v))) return "—";
    const num = Number(v);
    if (Math.abs(num) <= 1.5) return `${Math.round(num * 100)}%`;
    return `${Math.round(num)}%`;
  }

  function signalSeverity(key, raw) {
    if (raw === null || raw === undefined) return "neutral";
    const v = Number(raw);
    if (!Number.isFinite(v)) return "neutral";
    switch (key) {
      case "savings_rate":      return v >= 0.2 ? "good" : v >= 0.05 ? "warn" : "bad";
      case "discretionary_ratio": return v < 0.3 ? "good" : v < 0.45 ? "warn" : "bad";
      case "fixed_ratio":       return v < 0.45 ? "good" : v < 0.6 ? "warn" : "bad";
      case "debt_ratio":        return v < 0.15 ? "good" : v < 0.3 ? "warn" : "bad";
      case "volatility":        return v < 0.5 ? "good" : v < 0.9 ? "warn" : "bad";
      case "budget_adherence":  return v >= 0.6 ? "good" : v >= 0.4 ? "warn" : "bad";
      default: return "neutral";
    }
  }

  function signalPct(key, raw) {
    if (raw === null || raw === undefined) return 0;
    const v = Number(raw);
    if (!Number.isFinite(v)) return 0;
    if (key === "savings_rate") return clamp(((v + 0.3) / 1.0) * 100, 0, 100);
    if (key === "volatility")   return clamp((v / 1.5) * 100, 0, 100);
    return clamp(v * 100, 0, 100);
  }

  function renderAgent() {
    const planner = state.planner || {};
    const summary = state.summary || {};
    const profile = planner.profile || {};
    const signals = profile.signals || {};
    const alerts = Array.isArray(planner.alerts) ? planner.alerts : [];
    const insights = Array.isArray(planner.insights) ? planner.insights : [];
    const tips = (Array.isArray(planner.ai_tips) && planner.ai_tips.length)
      ? planner.ai_tips
      : (Array.isArray(state.tips) ? state.tips : []);

    if (el.agentPersona) el.agentPersona.textContent = profile.persona || "—";
    if (el.agentPersonaConf) {
      const c = profile.confidence;
      el.agentPersonaConf.textContent = Number.isFinite(Number(c))
        ? `conf. ${Math.round(Number(c) * 100)}%` : "conf. —";
    }
    if (el.agentPersonaSummary) {
      el.agentPersonaSummary.textContent = profile.summary
        || "Mande um comando ou registre um lançamento para a IA traçar seu perfil.";
    }
    if (el.agentPersonaReasons) {
      const reasons = Array.isArray(profile.reasons) ? profile.reasons : [];
      el.agentPersonaReasons.innerHTML = reasons.length
        ? reasons.slice(0, 3).map(r => `<li>${escHtml(String(r))}</li>`).join("")
        : "";
    }

    const score = Number(planner.health_score);
    const hasScore = Number.isFinite(score);
    if (el.agentScoreHero) el.agentScoreHero.textContent = hasScore ? Math.round(score) : "—";
    if (el.agentGaugeValue) el.agentGaugeValue.textContent = hasScore ? Math.round(score) : "—";
    if (el.agentGaugeFg) {
      const len = clamp(hasScore ? score : 0, 0, 100);
      el.agentGaugeFg.setAttribute("stroke-dasharray", `${len.toFixed(1)} 100`);
    }
    if (el.agentScoreNote) {
      if (!hasScore) {
        el.agentScoreNote.textContent = "Cadastre receitas e despesas para ver seu score.";
      } else if (score >= 70) {
        el.agentScoreNote.textContent = "Sua saúde financeira está sólida. Continue assim!";
      } else if (score >= 45) {
        el.agentScoreNote.textContent = "Saúde financeira em ritmo intermediário. Pequenos ajustes ajudam.";
      } else {
        el.agentScoreNote.textContent = "Atenção: bons hábitos agora destravam muito espaço.";
      }
    }

    const forecast = n(summary.prediction_expense_month);
    if (el.agentForecastValue) el.agentForecastValue.textContent = fmtCurrency(forecast);
    if (el.agentForecastMethod) {
      const method = summary.prediction_method || "—";
      el.agentForecastMethod.textContent = method === "no_data" ? "aguardando dados" : method;
    }
    const conf = Number(summary.prediction_confidence);
    const confPct = Number.isFinite(conf) ? Math.round(conf * 100) : 0;
    if (el.agentForecastConf) el.agentForecastConf.style.width = `${confPct}%`;
    if (el.agentForecastConfText) el.agentForecastConfText.textContent = Number.isFinite(conf) ? `${confPct}%` : "—";
    if (el.agentForecastComponents) {
      const comps = summary.prediction_components || {};
      const weights = summary.prediction_weights || {};
      const keys = Object.keys(comps);
      if (!keys.length) {
        el.agentForecastComponents.innerHTML = "";
      } else {
        const names = { avg_daily: "média diária", ewma: "suavização", trend: "tendência", seasonal: "sazonalidade" };
        el.agentForecastComponents.innerHTML = keys.map(k => {
          const w = Number(weights[k]);
          const wPct = Number.isFinite(w) ? Math.round(w * 100) : 0;
          return `<li><span>${escHtml(names[k] || k)}</span><strong>${escHtml(fmtCurrency(comps[k]))}</strong><small>${wPct}%</small></li>`;
        }).join("");
      }
    }

    const spentMonth = n(summary.expense_month);
    const forecastVal = n(summary.prediction_expense_month);
    const progressPct = forecastVal > 0 ? clamp((spentMonth / forecastVal) * 100, 0, 130) : 0;
    const remaining = Math.max(forecastVal - spentMonth, 0);
    if (el.agentForecastProgressPct) {
      el.agentForecastProgressPct.textContent = forecastVal > 0 ? `${Math.round(progressPct)}%` : "—";
    }
    if (el.agentForecastProgressFill) {
      el.agentForecastProgressFill.style.width = `${Math.min(progressPct, 100).toFixed(0)}%`;
      el.agentForecastProgressFill.classList.toggle("is-over", progressPct > 95);
    }
    if (el.agentForecastSpent) el.agentForecastSpent.textContent = fmtCurrency(spentMonth);
    if (el.agentForecastRemaining) el.agentForecastRemaining.textContent = fmtCurrency(remaining);

    const compsForPace = summary.prediction_components || {};
    const dailyPace = n(compsForPace.avg_daily) || (forecastVal > 0 ? forecastVal / 30 : 0);
    if (el.agentForecastPace) el.agentForecastPace.textContent = dailyPace > 0 ? fmtCurrency(dailyPace) : "—";

    const projBalance = planner.projected_balance;
    if (el.agentForecastBalance) {
      el.agentForecastBalance.textContent = Number.isFinite(Number(projBalance)) ? fmtCurrency(projBalance) : "—";
    }
    if (el.agentForecastBalanceNote) {
      const months = Array.isArray(planner.projection) ? planner.projection.length : null;
      el.agentForecastBalanceNote.textContent = months
        ? `projeção em ${months} mês${months > 1 ? "es" : ""}`
        : "no fim do horizonte";
    }
    if (el.agentForecastCoverage) {
      const days = Number(summary.prediction_coverage_days);
      const hist = Number(summary.prediction_history_months);
      const parts = [];
      if (Number.isFinite(days) && days > 0) parts.push(`${days} dia${days > 1 ? "s" : ""} de dados`);
      if (Number.isFinite(hist) && hist > 0) parts.push(`${hist} ${hist > 1 ? "meses" : "mês"} de histórico`);
      el.agentForecastCoverage.textContent = parts.length ? parts.join(" • ") : "ainda coletando";
    }

    if (el.agentSignals) {
      const keys = Object.keys(SIGNAL_LABELS);
      el.agentSignals.innerHTML = keys.map(key => {
        const raw = signals[key];
        const sev = signalSeverity(key, raw);
        const widthPct = signalPct(key, raw);
        const info = SIGNAL_LABELS[key];
        return `
          <div class="agent-signal agent-signal-${sev}">
            <div class="agent-signal-head">
              <span class="agent-signal-name">${escHtml(info.label)}</span>
              <strong class="agent-signal-value">${escHtml(fmtPctSigned(raw))}</strong>
            </div>
            <div class="agent-signal-bar"><span style="width:${widthPct.toFixed(0)}%"></span></div>
            <small class="agent-signal-hint">${escHtml(info.hint)}</small>
          </div>`;
      }).join("");
    }

    if (el.agentAlertsCount) el.agentAlertsCount.textContent = String(alerts.length);
    if (el.agentAlerts) {
      if (!alerts.length) {
        el.agentAlerts.innerHTML = '<p class="empty-msg">Tudo tranquilo. Sem alertas no momento.</p>';
      } else {
        el.agentAlerts.innerHTML = alerts.slice(0, 4).map(a => {
          const lvl = String(a.level || "info").toLowerCase();
          const title = escHtml(String(a.title || "Atenção"));
          const msg = escHtml(String(a.message || ""));
          return `
            <div class="agent-alert agent-alert-${lvl}">
              <span class="agent-alert-dot"></span>
              <div class="agent-alert-body">
                <strong>${title}</strong>
                <p>${msg}</p>
              </div>
            </div>`;
        }).join("");
      }
    }

    if (el.agentTips) {
      const useTips = tips.length ? tips : DEFAULT_TIPS;
      el.agentTips.innerHTML = useTips.slice(0, 4).map((t, i) => `
        <div class="agent-tip">
          <span class="agent-tip-num">${i + 1}</span>
          <p>${escHtml(t)}</p>
        </div>`).join("");
    }

    if (el.agentInsights) {
      if (!insights.length) {
        el.agentInsights.innerHTML = '<li class="empty-msg-inline">Os insights aparecem conforme você registra suas finanças.</li>';
      } else {
        el.agentInsights.innerHTML = insights.map(t => `<li>${escHtml(t)}</li>`).join("");
      }
    }

    const last = state.lastInteraction;
    if (el.agentLast) el.agentLast.textContent = last?.label || "Aguardando";
    if (el.agentLastTime) el.agentLastTime.textContent = last?.time ? fmtTime(last.time) : "—";
    if (el.agentLastBox) {
      if (!last) {
        el.agentLastBox.innerHTML = '<p class="empty-msg">Mande um comando no chat para ver como a IA interpretou.</p>';
      } else {
        const slots = last.slots || {};
        const slotPairs = [];
        if (slots.amount != null && slots.amount !== "") slotPairs.push(["Valor", fmtCurrency(slots.amount)]);
        if (slots.category) slotPairs.push(["Categoria", humanCat(slots.category)]);
        if (slots.goal_name) slotPairs.push(["Meta", String(slots.goal_name)]);
        if (slots.months) slotPairs.push(["Meses", String(slots.months)]);
        if (slots.n) slotPairs.push(["Itens", String(slots.n)]);
        const slotsHtml = slotPairs.length
          ? `<div class="agent-last-slots">${slotPairs.map(([k, v]) => `<span><em>${escHtml(k)}</em>${escHtml(v)}</span>`).join("")}</div>`
          : '<p class="agent-last-empty">Sem entidades extraídas.</p>';
        const confPct = Number.isFinite(Number(last.confidence)) ? Math.round(Number(last.confidence) * 100) : null;
        el.agentLastBox.innerHTML = `
          <div class="agent-last-head">
            <span class="agent-last-label">Intenção</span>
            <strong>${escHtml(last.label)}</strong>
            ${confPct != null ? `<span class="agent-last-conf">${confPct}%</span>` : ""}
          </div>
          ${last.text ? `<p class="agent-last-text">"${escHtml(last.text)}"</p>` : ""}
          ${slotsHtml}
          ${last.reply ? `<div class="agent-last-reply"><span>Resposta</span><p>${escHtml(last.reply)}</p></div>` : ""}`;
      }
    }

    renderAgentKpis({ summary, planner, profile, alerts, tips, signals });
    renderAgentPersonaDetail(profile);
    renderAgentMeta({ summary });
    renderSidebarAi({ profile, planner });

    pulseAgent();
  }

  function pulseAgent() {
    document.querySelectorAll(".agent-section, .agent-kpis").forEach(grid => {
      grid.classList.remove("is-pulsing");
      void grid.offsetWidth;
      grid.classList.add("is-pulsing");
    });
  }

  // ====== KPI STRIP ======
  function renderAgentKpis({ summary, planner, profile, alerts, tips, signals }) {
    const forecastVal = n(summary.prediction_expense_month);
    const spentMonth = n(summary.expense_month);
    const conf = Number(summary.prediction_confidence);

    if (el.agentKpiForecast) el.agentKpiForecast.textContent = forecastVal > 0 ? fmtCurrency(forecastVal) : "—";
    if (el.agentKpiForecastMeta) {
      const method = summary.prediction_method;
      el.agentKpiForecastMeta.textContent = (!method || method === "no_data") ? "aguardando" : method;
    }
    if (el.agentKpiSpent) el.agentKpiSpent.textContent = fmtCurrency(spentMonth);
    if (el.agentKpiSpentMeta) {
      const pct = forecastVal > 0 ? Math.round((spentMonth / forecastVal) * 100) : 0;
      el.agentKpiSpentMeta.textContent = forecastVal > 0 ? `${pct}% do previsto` : "ainda sem previsão";
    }
    if (el.agentKpiAlerts) el.agentKpiAlerts.textContent = String(alerts.length);
    if (el.agentKpiAlertsMeta) {
      if (!alerts.length) {
        el.agentKpiAlertsMeta.textContent = "tudo tranquilo";
      } else {
        const critical = alerts.filter(a => String(a.level || "").toLowerCase() === "critical").length;
        el.agentKpiAlertsMeta.textContent = critical
          ? `${critical} crítico${critical > 1 ? "s" : ""}`
          : "ver detalhes abaixo";
      }
    }
    const tipsCount = Array.isArray(tips) ? tips.length : 0;
    if (el.agentKpiTips) el.agentKpiTips.textContent = String(tipsCount);
    if (el.agentKpiConf) {
      el.agentKpiConf.textContent = Number.isFinite(conf) ? `${Math.round(conf * 100)}%` : "—";
    }
    const goalsArr = Array.isArray(state.goals) ? state.goals : [];
    if (el.agentKpiGoals) el.agentKpiGoals.textContent = String(goalsArr.length);
    if (el.agentKpiGoalsMeta) {
      if (!goalsArr.length) {
        el.agentKpiGoalsMeta.textContent = "defina objetivos";
      } else {
        const avg = Math.round(goalsArr.reduce((acc, g) => acc + clamp(n(g.percent), 0, 100), 0) / goalsArr.length);
        el.agentKpiGoalsMeta.textContent = `${avg}% concluído (médio)`;
      }
    }
  }

  function renderAgentPersonaDetail(profile) {
    if (!el.agentPersonaDetailName) return;
    const persona = profile.persona || null;
    if (el.agentPersonaDetailBadge) {
      el.agentPersonaDetailBadge.textContent = persona ? persona.slice(0, 2).toUpperCase() : "—";
    }
    el.agentPersonaDetailName.textContent = persona || "Aguardando dados";
    if (el.agentPersonaDetailConf) {
      const c = profile.confidence;
      el.agentPersonaDetailConf.textContent = Number.isFinite(Number(c))
        ? `confiança ${Math.round(Number(c) * 100)}%` : "confiança —";
    }
    if (el.agentPersonaDetailSummary) {
      el.agentPersonaDetailSummary.textContent = profile.summary
        || "Cadastre alguns lançamentos no chat para a IA gerar o seu perfil.";
    }
    if (el.agentPersonaDetailReasons) {
      const reasons = Array.isArray(profile.reasons) ? profile.reasons : [];
      el.agentPersonaDetailReasons.innerHTML = reasons.length
        ? reasons.map(r => `<li>${escHtml(String(r))}</li>`).join("")
        : '<li class="empty-msg-inline">Razões aparecem quando houver dados suficientes.</li>';
    }
    if (el.agentPersonaBench) {
      const personasList = ["Conservador", "Equilibrado", "Investidor", "Impulsivo", "Endividado"];
      const signals = profile.signals || {};
      const sr = clamp(((Number(signals.savings_rate) || 0) + 0.3), 0, 1);
      const disc = clamp(Number(signals.discretionary_ratio) || 0, 0, 1);
      const debt = clamp(Number(signals.debt_ratio) || 0, 0, 1);
      const vol = clamp((Number(signals.volatility) || 0) / 1.5, 0, 1);
      const goal = clamp(Number(signals.goal_progress) || 0, 0, 1);
      const ba = clamp(Number(signals.budget_adherence) || 0, 0, 1);
      const targets = {
        Conservador: { sr: .78, disc: .18, debt: .05, vol: .18, goal: .45, ba: .85 },
        Equilibrado: { sr: .45, disc: .32, debt: .18, vol: .38, goal: .35, ba: .60 },
        Investidor:  { sr: .62, disc: .22, debt: .10, vol: .30, goal: .70, ba: .72 },
        Impulsivo:   { sr: .18, disc: .62, debt: .30, vol: .78, goal: .15, ba: .30 },
        Endividado:  { sr: .05, disc: .20, debt: .80, vol: .55, goal: .15, ba: .28 },
      };
      const dist = personasList.map(p => {
        const t = targets[p];
        const d = Math.sqrt(
          1.2 * (sr - t.sr) ** 2 +
          1.0 * (disc - t.disc) ** 2 +
          1.1 * (debt - t.debt) ** 2 +
          0.9 * (vol - t.vol) ** 2 +
          0.6 * (goal - t.goal) ** 2 +
          0.8 * (ba - t.ba) ** 2
        );
        return { p, d };
      }).sort((a, b) => a.d - b.d);
      const maxD = Math.max(...dist.map(x => x.d)) || 1;
      el.agentPersonaBench.innerHTML = dist.map(x => {
        const closeness = clamp((1 - x.d / maxD) * 100, 4, 100);
        const isActive = persona && x.p === persona;
        return `
          <div class="agent-persona-bench-row${isActive ? " is-active" : ""}">
            <span>${escHtml(x.p)}</span>
            <div class="agent-persona-bench-bar"><span style="width:${closeness.toFixed(0)}%"></span></div>
            <em>${closeness.toFixed(0)}%</em>
          </div>`;
      }).join("");
    }
  }

  function renderAgentMeta({ summary }) {
    if (el.agentMetaCoverage) {
      const days = Number(summary.prediction_coverage_days);
      el.agentMetaCoverage.textContent = Number.isFinite(days) && days > 0 ? `${days}d` : "—";
    }
    if (el.agentMetaSignals) {
      el.agentMetaSignals.textContent = String(Object.keys(SIGNAL_LABELS).length);
    }
  }

  function renderSidebarAi({ profile, planner }) {
    const persona = profile.persona;
    if (el.sidebarAiPersona) el.sidebarAiPersona.textContent = persona || "—";
    if (el.sidebarAiScore) {
      const s = Number(planner.health_score);
      el.sidebarAiScore.textContent = Number.isFinite(s) ? String(Math.round(s)) : "—";
      el.sidebarAiScore.classList.remove("score-bad", "score-warn", "score-good");
      if (Number.isFinite(s)) {
        el.sidebarAiScore.classList.add(s < 45 ? "score-bad" : s < 70 ? "score-warn" : "score-good");
      }
    }
    if (el.sidebarAiLast) {
      const last = state.lastInteraction;
      el.sidebarAiLast.textContent = last?.label || (persona ? "Pronto" : "—");
    }
    if (el.sidebarStatusText) {
      const last = state.lastInteraction;
      if (last?.time) {
        el.sidebarStatusText.textContent = `Resposta ${fmtTime(last.time)}`;
      } else if (persona) {
        el.sidebarStatusText.textContent = `Perfil ${persona}`;
      } else {
        el.sidebarStatusText.textContent = "Pronta para responder";
      }
    }
  }

  // ====== RENDER: GOALS ======
  function renderGoals() {
    if (!el.goalsList) return;
    const goals = state.goals;

    // Hero stats (cards no topo da página Metas)
    if (el.goalsHeroStats) {
      if (!goals.length) {
        el.goalsHeroStats.hidden = true;
      } else {
        el.goalsHeroStats.hidden = false;
        const totalSaved = goals.reduce((acc, g) => acc + n(g.current), 0);
        const avgPct = Math.round(goals.reduce((acc, g) => acc + clamp(n(g.percent), 0, 100), 0) / goals.length);
        if (el.goalsCount) el.goalsCount.textContent = String(goals.length);
        if (el.goalsSaved) el.goalsSaved.textContent = fmtCurrency(totalSaved);
        if (el.goalsAvg) el.goalsAvg.textContent = `${avgPct}%`;
      }
    }

    if (!goals.length) {
      el.goalsList.innerHTML = `
        <div class="goals-empty">
          <div class="goals-empty-icon">
            <svg viewBox="0 0 48 48" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><circle cx="24" cy="24" r="20"/><circle cx="24" cy="24" r="12"/><circle cx="24" cy="24" r="4"/></svg>
          </div>
          <strong>Primeira meta</strong>
          <p>Um nome claro já reduz pela metade a distância entre “um dia…” e valor na conta.</p>
          <ul class="goals-empty-points">
            <li>Comece por algo em 3 meses ou menos para ver vitórias logo.</li>
            <li>Defina o valor inteiro mesmo que precise ajustar depois.</li>
            <li>A cada entrada no chat pergunte quanto já guardou e deixe a Valor.ia atualizar o anel.</li>
          </ul>
          <button type="button" class="btn btn-primary" data-open-goal>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 5v14M5 12h14"/></svg>
            Criar nova meta
          </button>
        </div>`;
      return;
    }

    const RING_R = 22;
    const RING_C = 2 * Math.PI * RING_R;

    el.goalsList.innerHTML = goals.map(g => {
      const pct = clamp(Math.round(g.percent), 0, 100);
      const isDone = pct >= 100;
      const motivation = isDone ? "Meta concluída! Hora de comemorar."
        : pct >= 60 ? `Falta pouco — ${100 - pct}% para completar.`
        : pct >= 25 ? `${pct}% já alcançado. Continue firme.`
        : "Os primeiros passos importam. Mantenha a consistência.";

      const dashOffset = RING_C * (1 - pct / 100);
      const stateClass = isDone ? "goal-card-done" : pct >= 60 ? "goal-card-near" : "goal-card-progress";

      return `
        <article class="goal-card ${stateClass}">
          <div class="goal-card-top">
            <div class="goal-ring" aria-hidden="true">
              <svg viewBox="0 0 56 56">
                <circle cx="28" cy="28" r="${RING_R}" class="goal-ring-bg"/>
                <circle cx="28" cy="28" r="${RING_R}" class="goal-ring-fg"
                  stroke-dasharray="${RING_C.toFixed(2)}"
                  stroke-dashoffset="${dashOffset.toFixed(2)}"/>
              </svg>
              <span class="goal-ring-label">${pct}%</span>
            </div>
            <div class="goal-card-info">
              <strong class="goal-card-title">${escHtml(g.name)}</strong>
              <span class="goal-card-amount">${escHtml(fmtCurrency(g.current))} <small>de ${escHtml(fmtCurrency(g.target))}</small></span>
              <span class="goal-card-date">${g.date ? `Prazo: ${escHtml(fmtDate(g.date))}` : "Sem prazo definido"}</span>
            </div>
          </div>
          <div class="goal-track"><div class="goal-fill" style="width:${pct}%"></div></div>
          <p class="goal-note">${escHtml(motivation)}</p>
          ${g.monthly > 0 && !isDone ? `<div class="goal-tip"><span class="goal-tip-dot"></span>Reserve cerca de <strong>${escHtml(fmtCurrency(g.monthly))}/mês</strong> para manter o ritmo.</div>` : ""}
          <div class="goal-actions">
            <button type="button" class="goal-aporte-btn" data-aporte-goal="${escHtml(g.name)}" title="Adicionar valor à meta">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 5v14M5 12h14"/></svg>
              Aportar
            </button>
            <button type="button" class="btn-danger" data-remove-goal="${g.id}" data-goal-name="${escHtml(g.name)}">Remover</button>
          </div>
        </article>`;
    }).join("");
  }

  // ====== RENDER: LEARN ======
  function renderTips() {
    if (!el.tipsList) return;
    const tips = state.tips.length ? state.tips : DEFAULT_TIPS;
    const labels = ["Passo rápido hoje", "Antes da próxima despesa", "Para manter o ritmo semanal", "Reflexão extra"];
    el.tipsList.innerHTML = tips.slice(0, 4).map((t, i) => `
      <div class="tip-card">
        <strong>${escHtml(labels[i] || "Dica")}</strong>
        <p>${escHtml(t)}</p>
      </div>
    `).join("");
  }

  // ====== RENDER ALL ======
  function renderAll() {
    renderStats();
    renderHomeChart();
    renderActivity();
    renderHomeExtras();
    renderGoals();
    renderTips();
    renderAgent();
    renderSuggestions();
  }

  // ====== DATA ======
  async function refreshData(silent = false) {
    state.loading = true;
    if (el.refreshBtn) el.refreshBtn.disabled = true;

    const results = await Promise.allSettled([
      api.summary(), api.planner(1), api.goals(),
      api.tips(), api.logs(20), api.transactions(20),
    ]);

    if (results[0].status === "fulfilled") state.summary = results[0].value || {};
    if (results[1].status === "fulfilled") state.planner = results[1].value || {};
    if (results[2].status === "fulfilled") state.goals = normalizeGoals(results[2].value?.goals || []);
    if (results[3].status === "fulfilled") state.tips = Array.isArray(results[3].value?.tips) ? results[3].value.tips : [];
    if (results[4].status === "fulfilled") state.logs = Array.isArray(results[4].value) ? results[4].value : [];
    if (results[5].status === "fulfilled") state.transactions = Array.isArray(results[5].value) ? results[5].value : [];

    const fails = results.filter(r => r.status === "rejected");
    if (fails.length && !silent) toast("Nem todos os dados foram atualizados.", "error");

    state.loading = false;
    if (el.refreshBtn) el.refreshBtn.disabled = false;
    renderAll();
  }

  // ====== AUDIO ======
  function stopAudio() {
    if (state.audio.el) { state.audio.el.pause(); state.audio.el.src = ""; state.audio.el = null; }
    if (state.audio.url) { URL.revokeObjectURL(state.audio.url); state.audio.url = ""; }
    if (el.ttsStopBtn) el.ttsStopBtn.hidden = true;
  }

  async function playTts(path) {
    try {
      stopAudio();
      const blob = await api.ttsBlob(path);
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      state.audio.el = audio;
      state.audio.url = url;
      if (el.ttsStopBtn) el.ttsStopBtn.hidden = false;
      audio.addEventListener("ended", () => stopAudio());
      audio.addEventListener("error", () => stopAudio());
      await audio.play().catch(() => stopAudio());
    } catch { stopAudio(); }
  }

  // ====== COMMAND HANDLING ======
  function friendlyError(msg) {
    const s = String(msg || "").trim();
    if (/empty_text/i.test(s)) return "Escreva algo para eu processar.";
    if (/text_too_long/i.test(s)) return "Texto longo demais. Tente algo mais curto.";
    if (/no_audio|silent_audio/i.test(s)) return "Não captei sua fala. Tente mais perto do microfone.";
    if (/stt_failed|invalid_audio/i.test(s)) return "Não entendi o áudio. Tente novamente.";
    if (/unauthorized|token/i.test(s)) return "Problema de autenticação com o servidor.";
    if (/goal_name_exists/i.test(s)) return "Já existe uma meta com esse nome.";
    if (/network|servidor|fetch/i.test(s)) return "Sem conexão com o servidor.";
    return s || "Algo deu errado. Tente novamente.";
  }

  async function handleResult(raw) {
    const ok = Boolean(raw?.ok);
    const reply = String(raw?.reply || raw?.details || raw?.error || "Não foi possível concluir.");
    const tts = raw?.tts || "";
    const heard = String(raw?.heard || "");
    const suggestions = Array.isArray(raw?.suggested_commands) ? raw.suggested_commands : [];
    const intent = String(raw?.intent || "unknown");

    state.lastInteraction = {
      intent,
      label: INTENT_LABELS[intent] || intent.replace(/_/g, " "),
      confidence: Number(raw?.confidence),
      slots: raw?.slots || {},
      text: heard || "",
      reply,
      time: new Date(),
      ok,
    };

    if (heard) addMsg(heard, "user");

    addMsg(reply, "bot");

    state.suggestions = suggestions.length ? suggestions : DEFAULT_SUGGESTIONS.slice();
    renderSuggestions();

    if (ok) {
      const label = INTENT_LABELS[intent] || "Comando";
      toast(`${label}: feito!`, "success");
    } else if (raw?.confirmation_required) {
      toast("Preciso confirmar um detalhe.", "info");
    } else {
      toast(reply, "error");
    }

    announce(reply);
    if (tts) await playTts(tts);
    await refreshData(true);
  }

  async function sendTextCommand(text) {
    const clean = String(text || "").trim();
    if (!clean) return;

    api.logEvent("CHAT", "Mensagem enviada pelo usuário", {
      texto: clean.length > 120 ? `${clean.slice(0, 119)}…` : clean,
    });

    addMsg(clean, "user");
    showTyping();
    setChatStatus("Analisando seu pedido…", "busy");

    if (!state.chatOpen) toggleChat(true);

    try {
      stopAudio();
      const result = await api.text(clean);
      await handleResult(result);
    } catch (err) {
      removeTyping();
      const msg = friendlyError(err.message);
      addMsg(msg, "bot");
      toast(msg, "error");
      setChatStatus("Algo deu errado", "error");
      setTimeout(() => setChatStatus("Online · pronta para ajudar", "idle"), 2500);
      api.logEvent("ERRO", "Falha ao enviar mensagem de texto", { erro: String(err?.message || err) });
      return;
    }
    setChatStatus("Online · pronta para ajudar", "idle");
  }

  // ====== VOICE ======
  function mergeFloat32(chunks) {
    const len = chunks.reduce((s, c) => s + c.length, 0);
    const out = new Float32Array(len);
    let off = 0;
    chunks.forEach(c => { out.set(c, off); off += c.length; });
    return out;
  }

  function downsample(samples, inRate, outRate) {
    if (outRate >= inRate) return samples;
    const ratio = inRate / outRate;
    const len = Math.max(1, Math.round(samples.length / ratio));
    const out = new Float32Array(len);
    for (let i = 0; i < len; i++) {
      const start = Math.round(i * ratio);
      const end = Math.min(samples.length, Math.round((i + 1) * ratio));
      let sum = 0, count = 0;
      for (let j = start; j < end; j++) { sum += samples[j]; count++; }
      out[i] = count ? sum / count : 0;
    }
    return out;
  }

  function encodeWav(samples, rate) {
    const buf = new ArrayBuffer(44 + samples.length * 2);
    const v = new DataView(buf);
    const ws = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
    ws(0, "RIFF"); v.setUint32(4, 36 + samples.length * 2, true);
    ws(8, "WAVE"); ws(12, "fmt ");
    v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
    v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true);
    v.setUint16(32, 2, true); v.setUint16(34, 16, true);
    ws(36, "data"); v.setUint32(40, samples.length * 2, true);
    let off = 44;
    for (let i = 0; i < samples.length; i++) {
      const s = Math.max(-1, Math.min(1, samples[i]));
      v.setInt16(off, s < 0 ? s * 0x8000 : s * 0x7fff, true);
      off += 2;
    }
    return new Blob([buf], { type: "audio/wav" });
  }

  async function startVoice() {
    if (!state.voice.supported || state.voice.recording || state.voice.submitting) return;

    try {
      stopAudio();
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
      state.voice.stream = stream;
      state.voice.recording = true;
      api.logEvent("MICROFONE", "Captura de áudio iniciada");
      updateVoiceUI();
      setChatStatus("Ouvindo sua voz…", "busy");

      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (AudioCtx) {
        const ctx = new AudioCtx();
        const source = ctx.createMediaStreamSource(stream);
        const processor = ctx.createScriptProcessor(4096, 1, 1);
        const gain = ctx.createGain();
        gain.gain.value = 0;
        state.voice.ctx = ctx;
        state.voice.source = source;
        state.voice.processor = processor;
        state.voice.pcm = [];
        state.voice.rate = ctx.sampleRate || 48000;
        state.voice.mode = "pcm";
        processor.onaudioprocess = (e) => {
          const d = e.inputBuffer?.getChannelData(0);
          if (d?.length) state.voice.pcm.push(new Float32Array(d));
        };
        source.connect(processor);
        processor.connect(gain);
        gain.connect(ctx.destination);
        try { await ctx.resume(); } catch {}
      } else {
        const mime = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus"]
          .find(t => MediaRecorder.isTypeSupported?.(t)) || "";
        const rec = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
        state.voice.mode = "recorder";
        state.voice.recorder = rec;
        state.voice.chunks = [];
        rec.ondataavailable = (e) => { if (e.data?.size) state.voice.chunks.push(e.data); };
        rec.onstop = async () => {
          const blob = new Blob(state.voice.chunks, { type: rec.mimeType || "audio/webm" });
          cleanupVoice();
          await submitAudioBlob(blob);
        };
        rec.start();
      }

      state.voice.timer = setTimeout(() => stopVoice(), 8000);
    } catch (err) {
      cleanupVoice();
      toast("Não consegui abrir o microfone.", "error");
      api.logEvent("ERRO", "Falha ao acessar o microfone", { erro: String(err?.message || err) });
    }
  }

  function stopVoice() {
    if (!state.voice.recording) return;

    api.logEvent("MICROFONE", "Captura de áudio encerrada");

    if (state.voice.mode === "pcm") {
      const merged = mergeFloat32(state.voice.pcm || []);
      const down = downsample(merged, state.voice.rate || 48000, 16000);
      const blob = merged.length ? encodeWav(down, 16000) : null;
      cleanupVoice();
      if (blob) submitAudioBlob(blob);
      else { updateVoiceUI(); toast("Não captei áudio.", "error"); }
      return;
    }

    if (state.voice.recorder?.state !== "inactive") state.voice.recorder?.stop();
  }

  function cleanupVoice() {
    clearTimeout(state.voice.timer);
    state.voice.timer = 0;
    try { state.voice.processor?.disconnect(); } catch {}
    try { state.voice.source?.disconnect(); } catch {}
    try { state.voice.ctx?.close(); } catch {}
    state.voice.stream?.getTracks().forEach(t => t.stop());
    Object.assign(state.voice, { recording: false, stream: null, recorder: null, chunks: [], ctx: null, source: null, processor: null, pcm: [], mode: "", rate: 16000 });
    updateVoiceUI();
  }

  async function submitAudioBlob(blob) {
    if (!blob?.size) { updateVoiceUI(); return; }
    state.voice.submitting = true;
    updateVoiceUI();
    showTyping();
    setChatStatus("Transcrevendo e interpretando…", "busy");

    try {
      const result = await api.audio(blob);
      await handleResult(result);
    } catch (err) {
      removeTyping();
      const msg = friendlyError(err.message);
      addMsg(msg, "bot");
      toast(msg, "error");
    } finally {
      state.voice.submitting = false;
      updateVoiceUI();
      setChatStatus("Online · pronta para ajudar", "idle");
    }
  }

  function updateVoiceUI() {
    if (el.voiceBtn) {
      el.voiceBtn.classList.toggle("is-recording", state.voice.recording);
      el.voiceBtn.disabled = state.voice.submitting;
    }
  }

  // ====== APORTE MODAL ======
  state.aporteTargetGoal = "";

  function openAporteModal(goalName) {
    const name = String(goalName || "").trim();
    if (!name) return;
    state.aporteTargetGoal = name;
    if (el.aporteTargetName) el.aporteTargetName.textContent = name;
    if (el.aporteAmount) el.aporteAmount.value = "";
    if (el.aporteModal) el.aporteModal.hidden = false;
    document.body.classList.add("modal-open");
    setTimeout(() => el.aporteAmount?.focus(), 80);
  }

  function closeAporteModal() {
    if (el.aporteModal) el.aporteModal.hidden = true;
    document.body.classList.remove("modal-open");
    state.aporteTargetGoal = "";
    if (el.aporteAmount) el.aporteAmount.value = "";
  }

  function submitAporte(e) {
    e?.preventDefault?.();
    const goal = state.aporteTargetGoal;
    const amount = n(el.aporteAmount?.value);
    if (!goal) { toast("Selecione uma meta.", "error"); return; }
    if (amount <= 0) { toast("Informe um valor maior que zero.", "error"); return; }
    const cmd = `aportar ${amount.toString().replace(".", ",")} na meta ${goal}`;
    closeAporteModal();
    sendTextCommand(cmd);
    if (!state.chatOpen) toggleChat(true);
  }

  // ====== BACK TO TOP (visible on help screen) ======
  function updateBackToTop() {
    if (!el.backToTop) return;
    const onHelp = state.screen === "ajuda";
    const scrollY = (el.app?.scrollTop ?? 0) || window.scrollY || document.documentElement.scrollTop || 0;
    const shouldShow = onHelp && scrollY > 320;
    el.backToTop.hidden = !onHelp;
    el.backToTop.classList.toggle("is-visible", shouldShow);
  }

  function scrollToTopSmooth() {
    try { window.scrollTo({ top: 0, behavior: "smooth" }); } catch { window.scrollTo(0, 0); }
    document.querySelector(".main-area")?.scrollTo?.({ top: 0, behavior: "smooth" });
  }

  // ====== GOAL CTA ANIMATION ======
  function flashGoalCta(button) {
    if (!button) return;
    button.classList.remove("is-clicked");
    void button.offsetWidth;
    button.classList.add("is-clicked");
    setTimeout(() => button.classList.remove("is-clicked"), 480);
  }

  // ====== GOALS MODAL ======
  function openGoalModal() {
    if (el.goalModal) el.goalModal.hidden = false;
    document.body.classList.add("modal-open");
    el.goalName?.focus();
  }

  function closeGoalModal() {
    if (el.goalModal) el.goalModal.hidden = true;
    document.body.classList.remove("modal-open");
    el.goalForm?.reset();
    updateGoalPreview();
  }

  function updateGoalPreview() {
    if (!el.goalPreview) return;
    const name = String(el.goalName?.value || "").trim() || "Sua meta";
    const target = n(el.goalTarget?.value);
    const date = String(el.goalDate?.value || "").trim();

    if (target > 0) {
      let suggestion = "";
      if (date) {
        const d = new Date(`${date}T00:00:00`);
        const today = new Date(); today.setHours(0, 0, 0, 0);
        const months = Math.max(1, Math.ceil((d - today) / (1000 * 60 * 60 * 24 * 30)));
        suggestion = `Reserve ~${fmtCurrency(target / months)}/mês.`;
      }
      el.goalPreview.innerHTML = `<strong>${escHtml(name)}</strong><p>Meta de ${escHtml(fmtCurrency(target))}${date ? ` até ${escHtml(fmtDate(date))}` : ""}. ${escHtml(suggestion)}</p>`;
    } else {
      el.goalPreview.innerHTML = "<p>Preencha os campos para ver o resumo da meta.</p>";
    }
  }

  async function submitGoal(e) {
    e.preventDefault();
    const payload = {
      name: String(el.goalName?.value || "").trim(),
      target_amount: n(el.goalTarget?.value),
      target_date: String(el.goalDate?.value || "").trim(),
    };

    if (!payload.name) { toast("Dê um nome para a meta.", "error"); return; }
    if (payload.target_amount <= 0) { toast("O valor precisa ser maior que zero.", "error"); return; }
    if (payload.target_date && payload.target_date < todayIso()) { toast("Escolha uma data futura.", "error"); return; }

    try {
      if (el.goalSubmit) el.goalSubmit.disabled = true;
      await api.createGoal(payload);
      toast("Meta criada!", "success");
      addMsg(`Meta "${payload.name}" criada com sucesso!`, "bot");
      closeGoalModal();
      switchScreen("metas");
      await refreshData(true);
    } catch (err) {
      toast(friendlyError(err.message), "error");
    } finally {
      if (el.goalSubmit) el.goalSubmit.disabled = false;
    }
  }

  function customConfirm({ title = "Tem certeza?", message = "", okLabel = "Confirmar" } = {}) {
    return new Promise((resolve) => {
      if (!el.confirmModal) { resolve(false); return; }
      if (el.confirmTitle) el.confirmTitle.textContent = title;
      if (el.confirmMessage) el.confirmMessage.textContent = message;
      if (el.confirmOk) el.confirmOk.textContent = okLabel;
      el.confirmModal.hidden = false;
      document.body.classList.add("modal-open");

      function cleanup(result) {
        el.confirmModal.hidden = true;
        document.body.classList.remove("modal-open");
        el.confirmOk?.removeEventListener("click", onOk);
        el.confirmCancel?.removeEventListener("click", onCancel);
        el.confirmBackdrop?.removeEventListener("click", onCancel);
        cleanupKeydown();
        resolve(result);
      }

      function onOk() { cleanup(true); }
      function onCancel() { cleanup(false); }
      function onKey(e) { if (e.key === "Escape") onCancel(); }
      function cleanupKeydown() { document.removeEventListener("keydown", onKey); }

      el.confirmOk?.addEventListener("click", onOk);
      el.confirmCancel?.addEventListener("click", onCancel);
      el.confirmBackdrop?.addEventListener("click", onCancel);
      document.addEventListener("keydown", onKey);

      el.confirmCancel?.focus();
    });
  }

  async function removeGoal(id, name) {
    const confirmed = await customConfirm({
      title: `Remover meta`,
      message: `Deseja realmente remover "${name || "esta meta"}"? Essa ação não pode ser desfeita.`,
      okLabel: "Remover",
    });
    if (!confirmed) return;
    try {
      await api.deleteGoal(id);
      toast("Meta removida.", "success");
      addMsg(`Meta "${name}" removida.`, "bot");
      await refreshData(true);
    } catch (err) {
      toast(friendlyError(err.message), "error");
    }
  }

  // ====== ONBOARDING ======
  function loadOnboarding() {
    const s = store.get("valoria.onboarding", null);
    return { done: !!s?.done, step: clamp(n(s?.step, 1), 1, 3), objective: String(s?.objective || ""), target: "", date: "" };
  }

  function saveOnboarding() { store.set("valoria.onboarding", state.onboarding); }

  function renderOnboarding() {
    if (!el.onboardingModal) return;
    el.onboardingModal.hidden = state.onboarding.done;
    if (state.onboarding.done) { document.body.classList.remove("modal-open"); return; }
    document.body.classList.add("modal-open");

    q(".onboard-step").forEach((s, i) => s.hidden = (i + 1) !== state.onboarding.step);
    if (el.onboardBack) el.onboardBack.hidden = state.onboarding.step === 1;
    if (el.onboardNext) el.onboardNext.textContent = state.onboarding.step === 3 ? "Criar meta" : "Continuar";
    if (el.onboardStepLabel) el.onboardStepLabel.textContent = `Passo ${state.onboarding.step} de 3`;
    if (el.onboardProgress) el.onboardProgress.style.width = `${(state.onboarding.step / 3) * 100}%`;

    q("[data-objective]").forEach(b => {
      const sel = b.dataset.objective === state.onboarding.objective;
      b.classList.toggle("is-selected", sel);
    });

    if (state.onboarding.step === 3) {
      const goalName = OBJECTIVE_NAMES[state.onboarding.objective] || "Minha primeira meta";
      if (el.onboardGoalName) el.onboardGoalName.textContent = `Nome: ${goalName}`;
    }
  }

  async function advanceOnboarding() {
    if (el.onboardError) el.onboardError.hidden = true;

    if (state.onboarding.step === 2 && !state.onboarding.objective) {
      if (el.onboardError) { el.onboardError.textContent = "Escolha um objetivo."; el.onboardError.hidden = false; }
      return;
    }

    if (state.onboarding.step === 3) {
      const target = n(el.onboardTarget?.value);
      const date = String(el.onboardDate?.value || "").trim();
      if (target <= 0) { if (el.onboardError) { el.onboardError.textContent = "Valor precisa ser maior que zero."; el.onboardError.hidden = false; } return; }
      if (!date) { if (el.onboardError) { el.onboardError.textContent = "Escolha uma data."; el.onboardError.hidden = false; } return; }

      const existing = new Set(state.goals.map(g => normalizeText(g.name)));
      let goalName = OBJECTIVE_NAMES[state.onboarding.objective] || "Minha primeira meta";
      let idx = 2;
      while (existing.has(normalizeText(goalName))) { goalName = `${OBJECTIVE_NAMES[state.onboarding.objective] || "Meta"} ${idx}`; idx++; }

      try {
        if (el.onboardNext) el.onboardNext.disabled = true;
        await api.createGoal({ name: goalName, target_amount: target, target_date: date });
        state.onboarding.done = true;
        saveOnboarding();
        renderOnboarding();
        toast("Primeira meta criada!", "success");
        addMsg(`Meta "${goalName}" criada! Veja seu progresso na aba Metas.`, "bot");
        switchScreen("metas");
        await refreshData(true);
      } catch (err) {
        toast(friendlyError(err.message), "error");
      } finally {
        if (el.onboardNext) el.onboardNext.disabled = false;
      }
      return;
    }

    state.onboarding.step++;
    saveOnboarding();
    renderOnboarding();
  }

  // ====== EVENTS ======
  function bindEvents() {
    el.menuToggle?.addEventListener("click", openSidebar);
    el.overlay?.addEventListener("click", () => { closeSidebar(); });

    q("[data-screen]", el.sidebar).forEach(b => b.addEventListener("click", () => switchScreen(b.dataset.screen)));
    q(".mobile-nav-btn[data-screen]").forEach(b => b.addEventListener("click", () => switchScreen(b.dataset.screen)));

    el.themeToggle?.addEventListener("click", () => applyTheme(state.theme === "dark" ? "light" : "dark"));
    el.refreshBtn?.addEventListener("click", () => refreshData());

    el.chatToggle?.addEventListener("click", () => toggleChat());
    el.chatClose?.addEventListener("click", () => toggleChat(false));
    el.mobileChatBtn?.addEventListener("click", () => toggleChat());
    el.heroChatBtn?.addEventListener("click", () => toggleChat(true));

    el.chatForm?.addEventListener("submit", (e) => {
      e.preventDefault();
      const val = el.chatInput?.value || "";
      if (val.trim()) { sendTextCommand(val); el.chatInput.value = ""; el.sendBtn.disabled = true; }
    });

    el.chatInput?.addEventListener("input", () => {
      if (el.sendBtn) el.sendBtn.disabled = !el.chatInput.value.trim();
    });

    el.chatSuggestions?.addEventListener("click", (e) => {
      const chip = e.target.closest("[data-suggestion]");
      if (chip) sendTextCommand(chip.dataset.suggestion);
    });

    el.voiceBtn?.addEventListener("click", () => {
      api.logEvent("USUARIO", "Botão do microfone clicado", {
        estado: state.voice.recording ? "parar" : "iniciar",
      });
      if (state.voice.recording) stopVoice();
      else startVoice();
    });

    el.ttsStopBtn?.addEventListener("click", () => stopAudio());

    document.addEventListener("click", (e) => {
      const cmd = e.target.closest("[data-cmd]");
      if (cmd) { sendTextCommand(cmd.dataset.cmd); if (!state.chatOpen) toggleChat(true); }

      const screenLink = e.target.closest("[data-screen-link]");
      if (screenLink) switchScreen(screenLink.dataset.screenLink);

      const goalBtn = e.target.closest("[data-open-goal]");
      if (goalBtn) {
        flashGoalCta(goalBtn);
        openGoalModal();
      }

      const aporteBtn = e.target.closest("[data-aporte-goal]");
      if (aporteBtn) {
        flashGoalCta(aporteBtn);
        openAporteModal(aporteBtn.dataset.aporteGoal);
      }

      if (e.target.closest("#back-to-top")) scrollToTopSmooth();

      const rm = e.target.closest("[data-remove-goal]");
      if (rm) removeGoal(rm.dataset.removeGoal, rm.dataset.goalName);
    });

    el.aporteClose?.addEventListener("click", closeAporteModal);
    el.aporteBackdrop?.addEventListener("click", closeAporteModal);
    el.aporteForm?.addEventListener("submit", submitAporte);
    q("[data-aporte-val]").forEach(b => b.addEventListener("click", () => {
      if (el.aporteAmount) { el.aporteAmount.value = b.dataset.aporteVal; el.aporteAmount.dispatchEvent(new Event("input")); }
    }));

    window.addEventListener("scroll", updateBackToTop, { passive: true });
    document.querySelector(".main-area")?.addEventListener("scroll", updateBackToTop, { passive: true });

    el.goalClose?.addEventListener("click", closeGoalModal);
    el.goalBackdrop?.addEventListener("click", closeGoalModal);
    el.goalForm?.addEventListener("submit", submitGoal);
    [el.goalName, el.goalTarget, el.goalDate].forEach(i => {
      i?.addEventListener("input", updateGoalPreview);
      i?.addEventListener("change", updateGoalPreview);
    });

    q("[data-goal-val]").forEach(b => b.addEventListener("click", () => {
      if (el.goalTarget) { el.goalTarget.value = b.dataset.goalVal; updateGoalPreview(); }
    }));

    q("[data-objective]").forEach(b => b.addEventListener("click", () => {
      state.onboarding.objective = b.dataset.objective;
      saveOnboarding();
      renderOnboarding();
    }));

    el.onboardBack?.addEventListener("click", () => {
      state.onboarding.step = clamp(state.onboarding.step - 1, 1, 3);
      saveOnboarding();
      renderOnboarding();
    });

    el.onboardNext?.addEventListener("click", advanceOnboarding);

    [el.onboardTarget, el.onboardDate].forEach(i => {
      i?.addEventListener("input", () => {
        if (!el.onboardPreview) return;
        const t = n(el.onboardTarget?.value);
        const d = String(el.onboardDate?.value || "");
        if (t > 0 && d) {
          const dt = new Date(`${d}T00:00:00`);
          const today = new Date(); today.setHours(0, 0, 0, 0);
          const months = Math.max(1, Math.ceil((dt - today) / (1000 * 60 * 60 * 24 * 30)));
          el.onboardPreview.innerHTML = `<strong>${escHtml(fmtCurrency(t))} até ${escHtml(fmtDate(d))}</strong><p>~${escHtml(fmtCurrency(t / months))}/mês</p>`;
        } else {
          el.onboardPreview.innerHTML = "<p>Preencha para ver o resumo.</p>";
        }
      });
    });

    q("[data-onboard-val]").forEach(b => b.addEventListener("click", () => {
      if (el.onboardTarget) el.onboardTarget.value = b.dataset.onboardVal;
      el.onboardTarget?.dispatchEvent(new Event("input"));
    }));

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        if (!el.aporteModal?.hidden) closeAporteModal();
        if (!el.goalModal?.hidden) closeGoalModal();
        if (state.voice.recording) stopVoice();
        if (state.chatOpen && window.innerWidth <= 1024) toggleChat(false);
      }
    });
  }

  // ====== INIT ======
  async function init() {
    state.goals = normalizeGoals(initial.goals || []);
    state.screen = store.get("valoria.screen", "inicio");
    state.theme = store.get("valoria.theme", null) || (document.documentElement.dataset.theme === "dark" ? "dark" : "light");
    state.onboarding = loadOnboarding();

    applyTheme(state.theme, false);
    api.logEvent("SITE", "Frontend conectado ao backend", {
      tela_inicial: state.screen,
      tema: state.theme,
      user_agent: (typeof navigator !== "undefined" ? navigator.userAgent : "").slice(0, 120),
    });
    window.addEventListener("beforeunload", () => {
      try { api.logEvent("SITE", "Frontend desconectado"); } catch {}
    });
    switchScreen(state.screen);
    bindEvents();
    updateGoalPreview();
    renderAll();

    if (state.chatOpen) el.app?.classList.add("chat-open");

    addMsg(
      "Oi! Eu sou a Valor.ia, sua assistente financeira com I.A. Fale comigo de forma natural: \"gastei 50 reais no mercado\", \"qual meu saldo\" ou \"mostrar minhas metas\". Eu interpreto seu pedido e confirmo antes de gravar valores importantes.",
      "bot",
    );

    const minDate = todayIso();
    if (el.goalDate) el.goalDate.min = minDate;
    if (el.onboardDate) el.onboardDate.min = minDate;

    if (!state.onboarding.done) renderOnboarding();

    const currentYear = String(new Date().getFullYear());
    ["sidebar-credit-year", "credits-year", "credits-year-bottom"].forEach(id => {
      const node = document.getElementById(id);
      if (node) node.textContent = currentYear;
    });

    // Subtle pulse on primary "Nova meta" buttons on the goals hero to invite action.
    q(".goals-hero .btn-primary[data-open-goal]").forEach(b => b.classList.add("is-pulse"));
    setTimeout(() => {
      q(".goals-hero .btn-primary[data-open-goal]").forEach(b => b.classList.remove("is-pulse"));
    }, 6000);

    updateBackToTop();

    await refreshData(true);
  }

  document.addEventListener("DOMContentLoaded", init);
})();
