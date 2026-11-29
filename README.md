# LocalTranslate

> **Discord 本地实时翻译** — 把外文消息自动翻成中文，跑在你自己电脑上，不联网、不上传、几乎零延迟。

[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-blue)]()
[![Engine](https://img.shields.io/badge/engine-Argos%20%2B%20CTranslate2-green)]()
[![License](https://img.shields.io/badge/license-MIT-lightgrey)]()

---

## 效果

- 每条外文消息下方自动出现一行**青绿色中文**，**不用点任何按钮**
- 消息被编辑后自动重翻（带「已编辑」标记）
- 中文消息自动跳过
- **完全本地**：翻译引擎和模型都在你电脑上，聊天内容不出本机
- 实测延迟：单条 **50–100 ms**（对比在线接口 ~700 ms）

---

## 仓库结构

```
LocalTranslate/
├── discord-plugin/
│   └── LocalTranslate.plugin.js     ← BetterDiscord 插件
├── server/
│   ├── setup.ps1                    ← 一键安装脚本
│   ├── server.py                    ← 本地翻译服务
│   ├── install_model.py             ← 下载翻译模型
│   ├── import_terms.py              ← 可选：导入中英 Excel 词表
│   ├── glossary.json                ← 缩写词表
│   └── memory.jsonl                 ← 人工翻译记忆
└── README.md
```

---

## 安装

### 前置要求

| 项目 | 要求 |
|---|---|
| 系统 | Windows 10 / 11 |
| Python | 3.10+（安装时勾选 *Add Python to PATH*） |
| Discord | 桌面版 |
| BetterDiscord | 已安装 → https://betterdiscord.app |
| 磁盘 | 约 300 MB |

### 方式 A：手动安装（3 分钟）

1. **下载仓库**（右上角 `Code → Download ZIP`）并解压
2. 进入 `server/` 目录，**双击 `setup.ps1`**
   - 若提示无法运行：右键 → *使用 PowerShell 运行*
   - 它会自动：装依赖 → 下模型（约 100MB）→ 部署服务 → 配开机自启
3. 把 `discord-plugin/LocalTranslate.plugin.js` 复制到
   ```
   %APPDATA%\BetterDiscord\plugins\
   ```
4. 重启 Discord → 设置 → BetterDiscord → 插件 → 开启 **LocalTranslate**

### 方式 B：让 AI Agent 帮你装

如果你在用带 Agent 的终端（DSH / Claude Code 等），直接把本仓库链接给它，说：

> 帮我安装这个 Discord 翻译插件：`https://github.com/你的用户名/LocalTranslate`
> 克隆后运行 `server/setup.ps1`，然后把 `discord-plugin/LocalTranslate.plugin.js` 复制到 `%APPDATA%\BetterDiscord\plugins`，最后重启 Discord。

### 验证

```powershell
curl http://127.0.0.1:8787/health
# {"ok": true, "service": "local-translate", "engine": "argos-ct2"}
```

---

## 自定义

服务目录（默认 `%LOCALAPPDATA%\LocalTranslate`）下的文件**改完即时生效**：

### `glossary.json` — 缩写词表

```json
{
  "expand":  { "wdym": "what do you mean", "brb": "be right back" },
  "annotate":{ "wdym": "你什么意思",       "brb": "马上回来" }
}
```

### `memory.jsonl` — 人工翻译记忆（一行一条）

```json
{"en": "gg wp, that was a close match", "zh": "打得好，打得漂亮，这局真是险胜"}
```

热添加：
```powershell
curl "http://127.0.0.1:8787/learn?en=原文&zh=译文"
```

### `terms.tsv` — 术语表（可选）

两列制表符分隔：`英文<TAB>中文`。适合游戏物品名、专有名词。
有中英对照 Excel 可转换：
```powershell
python import_terms.py 词表.xlsx
```

---

## 换颜色

编辑 `discord-plugin/LocalTranslate.plugin.js` 里的样式：

```css
.lt-translation {
  color: #4ec9b0 !important;       /* 文字颜色 */
  border-left: 2px solid #3ba99c;  /* 左侧竖线 */
}
```

改完重启 Discord。

---

## 常见问题

**没有译文？**
1. `curl http://127.0.0.1:8787/health` 确认服务在跑
2. BD 插件列表里确认已开启
3. 重启 Discord

**能翻日文/俄文吗？**
默认只装英→中。装其它语种：
```powershell
python -c "import argostranslate.package as P; P.update_package_index(); a=P.get_available_packages(); p=next(x for x in a if x.from_code=='ja' and x.to_code=='zh'); P.install_from_path(p.download())"
```
然后改插件里的 `source` 参数。

**启动慢？**
首次加载模型约 2 秒，之后单条 50–100 ms。

---

## 卸载

1. 删除 `%APPDATA%\BetterDiscord\plugins\LocalTranslate.plugin.js`
2. 删除启动文件夹里的 `LocalTranslate.vbs`
3. 删除 `%LOCALAPPDATA%\LocalTranslate`
4. 可选：`pip uninstall argostranslate ctranslate2 sentencepiece`

---

## 技术实现

```
Discord 消息
  → BetterDiscord 插件（DOM 变化监听 + 批量 10 条）
  → POST http://127.0.0.1:8787/translate
  → Argos Translate（Opus-MT + CTranslate2 int8 量化）
  → 青绿色译文渲染回消息下方
```

- 翻译引擎：`argostranslate` + `ctranslate2`（CPU int8）
- 服务端：Python 标准库 `http.server`，零框架依赖
- 数据：全部本地，无外发请求

## 许可

MIT
---

## 国内网络提示

`raw.githubusercontent.com` 在国内常被重置，插件直链可能打不开。
**内容完全一致**，可改用下面任一镜像：

- jsDelivr（推荐，快）：
  `https://fastly.jsdelivr.net/gh/yu-sheng-new/LocalTranslate@main/discord-plugin/LocalTranslate.plugin.js`
- gh-proxy：
  `https://gh-proxy.com/https://raw.githubusercontent.com/yu-sheng-new/LocalTranslate/main/discord-plugin/LocalTranslate.plugin.js`

整包下载（github.com 一般可直连）：
`https://github.com/yu-sheng-new/LocalTranslate/archive/refs/heads/main.zip`

> 下载后把 `.plugin.js` 放进 `%APPDATA%\BetterDiscord\plugins\` 即可。
---

## 给 AI Agent 的安装指南

如果你在用 AI 终端（DSH / Claude Code / Cursor 等），把下面这段直接丢给它，它就能照做：

> 帮我安装 `https://github.com/yu-sheng-new/LocalTranslate`：
> 1. **先检测**，不要直接装：
>    - `python --version` 是否 ≥ 3.10
>    - BetterDiscord 是否已注入：`%LOCALAPPDATA%\Discord\app-*\resources\` 下是否有 `app\index.js`
>    - `%APPDATA%\BetterDiscord\data\stable\plugins.json` 是否存在
>    - C 盘剩余 ≥ 300MB
> 2. 缺什么先告诉我，我同意后再下载安装
> 3. 克隆仓库到临时目录
> 4. 运行 `server/setup.ps1`（被拦截就用 `powershell -ExecutionPolicy Bypass -File server/setup.ps1`）
> 5. 把 `discord-plugin/LocalTranslate.plugin.js` 复制到 `%APPDATA%\BetterDiscord\plugins\`
> 6. 确认/写入 `plugins.json` 包含 `"LocalTranslate": true`
> 7. 重启 Discord，然后 `curl http://127.0.0.1:8787/health` 验证，并翻译一句测试
> 8. 最后报告：服务状态 / 插件状态 / 测试译文

### 常见失败点

| 现象 | 原因 | 处理 |
|---|---|---|
| `setup.ps1` 提示"无法加载脚本" | PowerShell 执行策略 | 加 `-ExecutionPolicy Bypass` |
| 服务连不上 8787 | pythonw 没起来 | 手动 `python server\server.py` 看报错 |
| 插件列表里没有它 | BD 没注入 / 被禁用 | 重跑 BD 安装器；或看 `plugins.json` 是否被 BD 改回 `false` |
| raw 链接 404 / 重置 | 国内屏蔽 raw.githubusercontent | 用 jsDelivr 镜像（见上一节） |
| 译文不出现 | 截断：消息本身含中文 | 这是设计行为，中文消息不翻 |