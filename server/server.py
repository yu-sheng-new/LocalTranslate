# -*- coding: utf-8 -*-
"""本地翻译服务 (Argos/Opus-MT + CTranslate2)
监听 127.0.0.1:8787
POST /translate  {"q": "text" | ["t1","t2"], "source": "en", "target": "zh"}
GET  /health
"""
import json
import re
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import argostranslate.translate as T

# ---------- 路径：跟随脚本所在目录（也可用环境变量 LOCALTRANSLATE_HOME 覆盖）----------
import os
BASE_DIR = os.environ.get("LOCALTRANSLATE_HOME") or os.path.dirname(os.path.abspath(__file__))

def _p(name):
    return os.path.join(BASE_DIR, name)

HOST = "127.0.0.1"
PORT = 8787
LOG_PATH = _p("requests.log")

_lock = threading.Lock()
_cache = {}
_CACHE_MAX = 4000

# ---------- 缩写词表 ----------
GLOSSARY_PATH = _p("glossary.json")
_gloss = {"expand": {}, "annotate": {}}
_gloss_mtime = 0.0
_abbr_re = None


def load_glossary():
    global _gloss, _gloss_mtime, _abbr_re
    import os
    try:
        m = os.path.getmtime(GLOSSARY_PATH)
        if m == _gloss_mtime and _abbr_re is not None:
            return _gloss
        with open(GLOSSARY_PATH, encoding="utf-8") as f:
            data = json.load(f)
        _gloss = {
            "expand": {str(k).lower(): str(v) for k, v in (data.get("expand") or {}).items()},
            "annotate": {str(k).lower(): str(v) for k, v in (data.get("annotate") or {}).items()},
        }
        keys = sorted(_gloss["expand"].keys(), key=len, reverse=True)
        _abbr_re = re.compile(
            r"(?<![\w])(" + "|".join(re.escape(k) for k in keys) + r")(?![\w])",
            re.IGNORECASE,
        ) if keys else None
        _gloss_mtime = m
    except Exception:
        traceback.print_exc()
    return _gloss


TRADE_RE = re.compile(r"(?<![A-Za-z0-9])([WH])\s*:\s*", re.IGNORECASE)
LEADER_RE = re.compile(r"(?<=\d)\s*[Ll]\b")


def expand_trade(text):
    """交易黑话：W: -> want:  H: -> have:  100L -> 100 leaders"""
    if not text:
        return text

    def rep(m):
        return "want: " if m.group(1).upper() == "W" else "have: "

    text = TRADE_RE.sub(rep, text)
    text = LEADER_RE.sub(" leaders", text)
    return text


def expand_abbr(text):
    """返回 (展开后的文本, 缩写注释列表)"""
    g = load_glossary()
    if not _abbr_re or not text:
        return text, []
    found = []
    seen = set()

    def repl(m):
        k = m.group(1).lower()
        if k not in seen:
            seen.add(k)
        return g["expand"].get(k, m.group(0))

    expanded = _abbr_re.sub(repl, text)
    for k in seen:
        zh = g["annotate"].get(k)
        if zh:
            found.append({"a": k, "en": g["expand"].get(k, ""), "zh": zh})
    return expanded, found[:8]


def translate_item(text, src, tgt):
    """单条翻译，返回 (译文, 注释, 来源标记)"""
    if not isinstance(text, str):
        text = str(text or "")
    s, t = norm(src), norm(tgt)
    if s == "en" and t == "zh":
        # ① 人工翻译记忆（整句，优先级最高）
        hit = memory_lookup(text)
        if hit:
            return hit, [], "memory"
        # ② 游戏术语表精确命中（物品名/台词，15 万条）
        th = term_lookup_exact(text)
        if th:
            return th, [], "term"
    # ③ 交易黑话 + 缩写展开 + 术语内联（把已知中文直接塞进译文，不再单独加注释行）
    expanded, abbr_notes = expand_abbr(expand_trade(text))
    masked, mapping = mask_terms(expanded)
    out = translate_one(masked, s, t)
    if mapping:
        out = unmask_terms(out, mapping)
        return out, [], "model+term"
    return out, [], "model"


def translate_any(q, src, tgt):
    src, tgt = norm(src), norm(tgt)
    if src == tgt:
        return q
    if isinstance(q, list):
        return [translate_item(t, src, tgt)[0] for t in q]
    return translate_item(q, src, tgt)[0]


# ---------- 人工翻译记忆库 ----------
MEM_PATH = _p("memory.jsonl")
_mem = {"exact": {}, "entries": []}
_mem_mtime = 0.0


def _norm_text(s):
    s = (s or "").lower()
    s = re.sub(r"[^\w\s\u4e00-\u9fff']", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def load_memory():
    global _mem, _mem_mtime
    import os
    try:
        m = os.path.getmtime(MEM_PATH)
        if m == _mem_mtime and _mem["entries"]:
            return _mem
        exact, entries = {}, []
        with open(MEM_PATH, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or line.startswith("//"):
                    continue
                try:
                    o = json.loads(line)
                except Exception:
                    continue
                en = _norm_text(o.get("en"))
                zh = str(o.get("zh") or "").strip()
                if not en or not zh:
                    continue
                exact[en] = zh
                entries.append((set(en.split()), zh))
        _mem = {"exact": exact, "entries": entries}
        _mem_mtime = m
    except Exception:
        pass
    return _mem


def memory_lookup(text):
    """精确命中 → 直接返回；否则做词级相似度匹配（≥0.78 视为同一句）"""
    mem = load_memory()
    n = _norm_text(text)
    if not n:
        return None
    hit = mem["exact"].get(n)
    if hit:
        return hit
    toks = set(n.split())
    if len(toks) < 4:
        return None
    best, best_score = None, 0.0
    for etoks, zh in mem["entries"]:
        union = len(toks | etoks)
        if not union:
            continue
        score = len(toks & etoks) / union
        if score > best_score:
            best_score, best = score, zh
    return best if (best and best_score >= 0.78) else None


def memory_append(en, zh):
    import os
    rec = json.dumps({"en": en, "zh": zh, "at": time.strftime("%Y-%m-%d %H:%M:%S")}, ensure_ascii=False)
    with open(MEM_PATH, "a", encoding="utf-8") as f:
        f.write(rec + "\n")
    global _mem_mtime
    _mem_mtime = 0.0
    return True


# ---------- 游戏术语表（Excel 导入 + 手工增补）----------
TERMS_PATH = _p("terms.tsv")
TERMS_EXTRA = _p("terms_extra.tsv")
_terms = {}
_terms_mtime = 0.0
_terms_maxwords = 1


def load_terms():
    global _terms, _terms_mtime, _terms_maxwords
    import os
    try:
        sig = []
        for p in (TERMS_PATH, TERMS_EXTRA):
            sig.append(os.path.getmtime(p) if os.path.exists(p) else 0)
        key = tuple(sig)
        if key == _terms_mtime and _terms:
            return _terms
        d, mx = {}, 1
        # 先读主表，再读手工增补（后者覆盖前者）
        for path in (TERMS_PATH, TERMS_EXTRA):
            if not os.path.exists(path):
                continue
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.rstrip("\n")
                    if not line:
                        continue
                    parts = line.split("\t")
                    if len(parts) != 2:
                        continue
                    en, zh = parts[0], parts[1]
                    k = _norm_text(en)
                    if not k or not zh:
                        continue
                    d[k] = zh
                    w = k.count(" ") + 1
                    if w > mx:
                        mx = w
        _terms = d
        _terms_maxwords = min(mx, 8)
        _terms_mtime = key
        print(f"[terms] {len(d)} entries, max_words={_terms_maxwords}", flush=True)
    except Exception:
        traceback.print_exc()
    return _terms


def term_lookup_exact(text):
    t = load_terms()
    if not t:
        return None
    return t.get(_norm_text(text))


TOKEN_RE = re.compile(r"[A-Za-z0-9][\w'&.\-]*")


def mask_terms(text, limit=3, min_single_len=4):
    """把句中已知术语替换成 [T0] 占位符，返回 (掩码文本, [(标记, 中文)])"""
    t = load_terms()
    if not t:
        return text, []
    toks = [(m.group(0), m.start(), m.end()) for m in TOKEN_RE.finditer(text)]
    if len(toks) < 1:
        return text, []
    used = [False] * len(toks)
    spans = []
    maxw = min(_terms_maxwords, 6, len(toks))
    for n in range(maxw, 0, -1):
        for i in range(0, len(toks) - n + 1):
            if any(used[i:i + n]):
                continue
            words = [toks[j][0] for j in range(i, i + n)]
            if n == 1 and len(words[0]) < min_single_len:
                continue
            phrase = _norm_text(" ".join(words))
            if not phrase:
                continue
            zh = t.get(phrase)
            if not zh:
                continue
            # 单字词或短词降级：只在内联不会太离谱时采用
            for j in range(i, i + n):
                used[j] = True
            spans.append((toks[i][1], toks[i + n - 1][2], zh))
            if len(spans) >= limit:
                break
        if len(spans) >= limit:
            break
    if not spans:
        return text, []
    spans.sort()
    mapping = []
    out_parts = []
    pos = 0
    for idx, (s, e, zh) in enumerate(spans):
        if s < pos:
            continue
        marker = f"[T{len(mapping)}]"
        out_parts.append(text[pos:s])
        out_parts.append(marker)
        mapping.append((marker, zh))
        pos = e
    out_parts.append(text[pos:])
    return "".join(out_parts), mapping


def unmask_terms(text, mapping):
    if not mapping:
        return text
    out = text
    for marker, zh in mapping:
        idx = marker[2:-1]
        for pat in (re.escape(marker), r"\[\s*" + idx + r"\s*\]", r"【\s*" + idx + r"\s*】", r"(?<![A-Za-z0-9])" + idx + r"(?![0-9])"):
            out = re.sub(pat, zh, out)
    # 清掉中文与术语之间多余的空格
    out = re.sub(r"[ \t]+(?=[\u4e00-\u9fff])", "", out)
    out = re.sub(r"(?<=[\u4e00-\u9fff])[ \t]+", "", out)
    out = re.sub(r"\s+", " ", out).strip()
    return out


def term_notes(text, limit=4):
    """在句子里找已知术语（只标多词术语，避免噪音），最长优先"""
    t = load_terms()
    if not t:
        return []
    words = _norm_text(text).split()
    if len(words) < 2:
        return []
    found, used = [], [False] * len(words)
    maxw = min(_terms_maxwords, 6, len(words))
    for n in range(maxw, 1, -1):
        for i in range(0, len(words) - n + 1):
            if any(used[i:i + n]):
                continue
            phrase = " ".join(words[i:i + n])
            zh = t.get(phrase)
            if zh:
                for j in range(i, i + n):
                    used[j] = True
                found.append({"a": phrase, "zh": zh, "k": "term"})
                if len(found) >= limit:
                    return found
    return found


def norm(code):
    c = (code or "").strip().lower().replace("_", "-")
    if c.startswith("zh"):
        return "zh"
    if c.startswith("en"):
        return "en"
    # argos 的语言码
    table = {
        "ja": "ja", "jp": "ja", "ko": "ko", "ru": "ru", "de": "de",
        "fr": "fr", "es": "es", "pt": "pt", "it": "it", "ar": "ar",
        "hi": "hi", "th": "th", "vi": "vi", "id": "id", "tr": "tr",
        "pl": "pl", "nl": "nl", "uk": "uk", "cs": "cs", "sv": "sv",
    }
    return table.get(c, "en")


def translate_one(text, src, tgt):
    if not text or not text.strip():
        return text
    key = (src, tgt, text)
    hit = _cache.get(key)
    if hit is not None:
        return hit
    # 长文本按句子切块，避免模型截断、也提高质量
    parts = _split_long(text)
    if len(parts) == 1:
        with _lock:
            out = T.translate(text, src, tgt)
    else:
        outs = []
        for p in parts:
            with _lock:
                outs.append(T.translate(p, src, tgt))
        out = " ".join(outs)
    if len(_cache) > _CACHE_MAX:
        _cache.clear()
    _cache[key] = out
    return out


def _split_long(text, limit=600):
    import re
    if len(text) <= limit:
        return [text]
    parts, cur = [], ""
    for sent in re.split(r"(?<=[.!?;:\u3002\uff01\uff1f\uff1b])\s+", text):
        if not sent:
            continue
        if cur and len(cur) + len(sent) + 1 > limit:
            parts.append(cur)
            cur = sent
        else:
            cur = (cur + " " + sent).strip() if cur else sent
    if cur:
        parts.append(cur)
    return parts or [text]


def translate_any(q, src, tgt):
    src, tgt = norm(src), norm(tgt)
    if src == tgt:
        return q
    if isinstance(q, list):
        return [translate_one(t, src, tgt) for t in q]
    return translate_one(q, src, tgt)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self._send(200, {"ok": True})

    def do_GET(self):
        if self.path.startswith("/health"):
            try:
                with open(_p("raw.log"), "a", encoding="utf-8") as f:
                    f.write(f"{time.strftime('%H:%M:%S')} HEALTH {self.path[:160]}\n")
            except Exception:
                pass
            self._send(200, {"ok": True, "service": "local-translate", "engine": "argos-ct2"})
            return
        if self.path.startswith("/learn"):
            from urllib.parse import urlparse, parse_qs
            qs = parse_qs(urlparse(self.path).query)
            en = qs.get("en", [""])[0]
            zh = qs.get("zh", [""])[0]
            if not en or not zh:
                self._send(400, {"ok": False, "error": "需要 en 和 zh 参数"})
                return
            memory_append(en, zh)
            self._send(200, {"ok": True, "learned": {"en": en, "zh": zh}})
            return
        if self.path.startswith("/translate"):
            from urllib.parse import urlparse, parse_qs
            qs = parse_qs(urlparse(self.path).query)
            self._handle(
                qs.get("q", [""])[0],
                qs.get("source", qs.get("from", ["en"]))[0],
                qs.get("target", qs.get("to", ["zh"]))[0],
            )
            return
        self._send(404, {"error": "not found"})

    def _handle(self, q, src, tgt):
        try:
            try:
                with open(_p("raw.log"), "a", encoding="utf-8") as f:
                    f.write(f"{time.strftime('%H:%M:%S')} qlen={len(str(q))} {src}->{tgt} :: {str(q)[:160]!r}\n")
            except Exception:
                pass
            t0 = time.perf_counter()
            if isinstance(q, list):
                outs, notes, tags = [], [], []
                for t in q:
                    o, n, tag = translate_item(t, src, tgt)
                    outs.append(o)
                    notes.append(n)
                    tags.append(tag)
                ms = (time.perf_counter() - t0) * 1000
                self.do_POST_log(q, ms, norm(src), norm(tgt))
                self._send(200, {
                    "translatedText": outs,
                    "notes": notes,
                    "results": [{"text": o, "src": tg} for o, tg in zip(outs, tags)],
                    "ms": round(ms, 1),
                })
            else:
                out, notes, tag = translate_item(q, src, tgt)
                ms = (time.perf_counter() - t0) * 1000
                self.do_POST_log(q, ms, norm(src), norm(tgt))
                self._send(200, {
                    "translatedText": out,
                    "notes": notes,
                    "results": [{"text": out, "src": tag}],
                    "ms": round(ms, 1),
                })
        except Exception as e:
            traceback.print_exc()
            self._send(500, {"error": str(e)})

    def do_POST(self):
        if not self.path.startswith("/translate"):
            self._send(404, {"error": "not found"})
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b"{}"
            try:
                with open(_p("raw.log"), "a", encoding="utf-8") as f:
                    f.write(f"{time.strftime('%H:%M:%S')} ct={self.headers.get('Content-Type')} len={len(raw)} :: {raw[:240]!r}\n")
            except Exception:
                pass
            data = json.loads(raw.decode("utf-8") or "{}")
            q = data.get("q", data.get("text", ""))
            src = data.get("source", data.get("from", "en"))
            tgt = data.get("target", data.get("to", "zh"))
            self._handle(q, src, tgt)
        except Exception as e:
            traceback.print_exc()
            self._send(500, {"error": str(e)})

    def do_POST_log(self, q, ms, src="", tgt=""):
        try:
            raw = json.dumps(q, ensure_ascii=False)
            if len(raw) > 300:
                raw = raw[:300] + "..."
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} ms={ms:.0f} {src}->{tgt} | {raw}\n")
        except Exception:
            pass

    def log_message(self, fmt, *args):
        pass


def main():
    # 预热：提前加载模型，避免第一条消息等 5 秒
    t0 = time.perf_counter()
    try:
        translate_one("warm up", "en", "zh")
        print(f"[warmup] ok in {(time.perf_counter()-t0)*1000:.0f} ms", flush=True)
    except Exception as e:
        print(f"[warmup] failed: {e}", flush=True)
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"[ready] http://{HOST}:{PORT}  (POST /translate)", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
