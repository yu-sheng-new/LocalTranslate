/**
 * @name LocalTranslate
 * @version 1.4.0
 * @author fujiang
 * @description 本地翻译 Discord 消息（Argos + CTranslate2，127.0.0.1:8787）。批量 10 条，青色显示，编辑后自动重翻。
 * @source local
 */

const BASE = "http://127.0.0.1:8787";
const BATCH = 10;
const EDIT_MARK = /[\s]*[（(]\s*(?:已\s*编\s*辑|edited)\s*[）)]/gi;
const MINE_SEL = ".lt-translation,.lt-notes,.lt-mem";
const BLOCK_TAGS = {
  DIV: 1, P: 1, LI: 1, PRE: 1, BLOCKQUOTE: 1,
  H1: 1, H2: 1, H3: 1, H4: 1, H5: 1, H6: 1, TR: 1,
};

module.exports = class LocalTranslate {
  constructor(meta) {
    this.meta = meta;
    this.obs = null;
    this.timer = null;
    this.queue = [];
    this.inflight = 0;
    this.maxInflight = 3;
    this._t = null;
    this.state = new WeakMap(); // el -> key
    this.stats = { scan: 0, sent: 0, cjk: 0, short: 0, long: 0, ok: 0, err: 0, edited: 0 };
    this.lastStat = 0;
    this.cjkSample = 0;
    this.verbose = false;
  }

  ping(tag) {
    try {
      const img = new Image();
      img.src = BASE + "/health?src=" + encodeURIComponent(tag) + "&t=" + Date.now();
    } catch (e) {}
  }

  start() {
    try {
      this.ping("start");
      this.style = document.createElement("style");
      this.style.textContent = `
        .lt-translation {
          display: block; margin-top: 3px; padding-left: 9px;
          border-left: 2px solid #3ba99c; color: #4ec9b0 !important;
          opacity: .96; font-size: .95em; line-height: 1.45;
          white-space: pre-wrap; word-break: break-word;
        }
        .lt-translation:hover { color: #6fe0c7 !important; }
        .lt-notes {
          display: block; margin-top: 2px; padding-left: 9px;
          color: #7fa8a0 !important; font-size: .82em; line-height: 1.3;
          opacity: .9; font-style: italic;
        }
        .lt-mem {
          display: inline-block; margin-left: 6px; padding: 0 5px;
          border-radius: 3px; background: rgba(78, 201, 176, .16);
          color: #4ec9b0 !important; font-size: .72em; vertical-align: middle;
        }`;
      document.head.appendChild(this.style);

      this.obs = new MutationObserver(() => {
        try { this.schedule(); } catch (e) {}
      });
      this.obs.observe(document.body, { childList: true, subtree: true });
      this.timer = setInterval(() => {
        try { this.scan(); } catch (e) { this.ping("scanerr:" + String(e && e.message).slice(0, 50)); }
        try { this.reportStats(); } catch (e) {}
      }, 2500);
      this.scan();
      this.ping("ready");
    } catch (e) {
      this.ping("starterr:" + String((e && e.message) || e).slice(0, 50));
    }
  }

  stop() {
    try {
      if (this.obs) this.obs.disconnect();
      clearInterval(this.timer);
      clearTimeout(this._t);
      document.querySelectorAll(MINE_SEL).forEach((n) => n.remove());
      this.style && this.style.remove();
    } catch (e) {}
  }

  reportStats() {
    const now = Date.now();
    if (now - this.lastStat < 30000) return;
    this.lastStat = now;
    const s = this.stats;
    this.ping(`stat scan=${s.scan} sent=${s.sent} cjk=${s.cjk} short=${s.short} long=${s.long} ok=${s.ok} err=${s.err} edited=${s.edited}`);
  }

  schedule() {
    if (this._t) return;
    this._t = setTimeout(() => { this._t = null; try { this.scan(); } catch (e) {} }, 300);
  }

  targets() {
    return document.querySelectorAll(
      '[id^="message-content-"], [class*="embedDescription"], [class*="embedFieldValue"]',
    );
  }

  // 不依赖布局的文本提取：跳过插件自己插入的节点；块级元素补换行
  extractText(el) {
    let out = "";
    const walk = (node) => {
      for (let i = 0; i < node.childNodes.length; i++) {
        const n = node.childNodes[i];
        if (n.nodeType === 3) { out += n.nodeValue; continue; }
        if (n.nodeType !== 1) continue;
        if (n.classList && (n.classList.contains("lt-translation") ||
            n.classList.contains("lt-notes") || n.classList.contains("lt-mem"))) continue;
        const tag = n.tagName;
        if (tag === "BR") { out += "\n"; continue; }
        if (tag === "IMG") { out += n.getAttribute("alt") || ""; continue; }
        walk(n);
        if (BLOCK_TAGS[tag]) out += "\n";
      }
    };
    walk(el);
    return out
      .replace(/\u00a0/g, " ")
      .replace(/\r/g, "")
      .replace(/[ \t]+/g, " ")
      .replace(/ *\n */g, "\n")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
  }

  cleanText(raw) {
    let text = raw;
    let edited = false;
    if (/[（(]\s*(?:已\s*编\s*辑|edited)\s*[）)]/i.test(text)) {
      edited = true;
      text = text.replace(EDIT_MARK, "\n");
    }
    text = text
      .replace(/\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日/g, " ")
      .replace(/\d{4}\s*年\s*\d{1,2}\s*月/g, " ")
      .replace(/\d{4}\s*年/g, " ")
      .replace(/(今天|昨天|前天)\s*(上午|下午|晚上)?\s*\d{1,2}:\d{2}/g, " ")
      .replace(/(上午|下午|晚上)\s*\d{1,2}:\d{2}/g, " ")
      .replace(/[ \t]+/g, " ")
      .replace(/ *\n */g, "\n")
      .replace(/\n{2,}/g, "\n")
      .trim();
    return { text, edited };
  }

  scan() {
    const els = this.targets();
    let added = 0;
    this.stats.scan++;
    for (let i = 0; i < els.length; i++) {
      const el = els[i];
      const key = this.cleanText(this.extractText(el));
      const sig = key.text + "|" + (key.edited ? 1 : 0);
      if (this.state.get(el) === sig) continue; // 内容没变，绝不动它
      this.state.set(el, sig);

      el.querySelectorAll(MINE_SEL).forEach((n) => n.remove());

      if (key.text.length < 2) { this.stats.short++; continue; }
      if (key.text.length > 300) this.stats.long++;
      if (key.edited) this.stats.edited++;
      if (/[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]/.test(key.text)) {
        this.stats.cjk++;
        if (this.cjkSample < 5) { this.cjkSample++; this.ping("cjk:" + key.text.slice(0, 40)); }
        continue;
      }
      if (!/[A-Za-z]{2,}/.test(key.text)) { this.stats.short++; continue; }
      const noUrl = key.text.replace(/https?:\/\/\S+/g, "").trim();
      if (noUrl.length < 2) { this.stats.short++; continue; }

      this.queue.push({ el, text: key.text, edited: key.edited, sig });
      added++;
    }
    if (added) this.pump();
  }

  pump() {
    while (this.queue.length && this.inflight < this.maxInflight) {
      const batch = this.queue.splice(0, BATCH);
      this.send(batch).catch(() => {
        batch.forEach((b) => this.state.delete(b.el));
        this.stats.err++;
      });
    }
  }

  async send(batch) {
    this.inflight++;
    this.stats.sent += batch.length;
    try {
      const res = await window.fetch(BASE + "/translate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ q: batch.map((b) => b.text), source: "en", target: "zh" }),
      });
      if (!res.ok) throw new Error("HTTP " + res.status);
      const data = await res.json();
      const arr = data && data.translatedText;
      if (!Array.isArray(arr)) throw new Error("bad payload");

      for (let i = 0; i < batch.length; i++) {
        const out = arr[i];
        const el = batch[i].el;
        if (this.state.get(el) !== batch[i].sig) continue; // 期间被改过，丢弃
        if (typeof out !== "string" || !out.trim()) continue;
        if (out.trim() === batch[i].text.trim()) continue;
        this.render(el, out + (batch[i].edited ? "（已编辑）" : ""));
        const ri = data.results && data.results[i];
        if (ri && ri.src === "memory") this.renderBadge(el, "人工记忆");
        const ns = data.notes && data.notes[i];
        if (ns && ns.length) this.renderNotes(el, ns);
        this.stats.ok++;
      }
    } finally {
      this.inflight--;
      if (this.queue.length) setTimeout(() => { try { this.pump(); } catch (e) {} }, 30);
    }
  }

  render(el, text) {
    try {
      const box = document.createElement("span");
      box.className = "lt-translation";
      box.textContent = text;
      el.appendChild(box);
    } catch (e) {}
  }

  renderNotes(el, notes) {
    try {
      const abbr = notes.filter((n) => n.k !== "term");
      const term = notes.filter((n) => n.k === "term");
      const lines = [];
      if (abbr.length) lines.push("缩写：" + abbr.map((n) => `${n.a} = ${n.zh}`).join(" · "));
      if (term.length) lines.push("术语：" + term.map((n) => `${n.a} = ${n.zh}`).join(" · "));
      if (!lines.length) return;
      const box = document.createElement("span");
      box.className = "lt-notes";
      box.textContent = lines.join(" ｜ ");
      el.appendChild(box);
    } catch (e) {}
  }

  renderBadge(el, text) {
    try {
      const b = document.createElement("span");
      b.className = "lt-mem";
      b.textContent = text;
      el.appendChild(b);
    } catch (e) {}
  }
};
