# Coze 视频优化工作流 — 产品需求文档 (PRD)

> 版本：v1.0 | 最后更新：2025-06-15

---

## 目录

1. [项目概述](#1-项目概述)
2. [系统架构](#2-系统架构)
3. [工作流一：视频智能剪辑](#3-工作流一视频智能剪辑)
4. [工作流二：视频转学习文档](#4-工作流二视频转学习文档)
5. [Web 前端页面](#5-web-前端页面)
6. [API 文档](#6-api-文档)
7. [部署架构](#7-部署架构)
8. [服务器资源清单](#8-服务器资源清单)
9. [已知问题与待办](#9-已知问题与待办)

---

## 1. 项目概述

### 1.1 产品定位

在 Coze 平台上搭建的视频优化工作流体系，提供两大核心能力：

- **视频智能剪辑** — 对网络视频进行转录、剪切、合成和添加字幕
- **视频转学习文档** — 将教学类视频自动转化为结构化 Markdown 文档

### 1.2 目标用户

- 内容创作者：快速剪辑视频、添加字幕
- 学习者：将课程/教学视频转为可阅读的学习笔记
- 知识管理用户：建立视频内容的知识库

### 1.3 核心原则

- **零侵入**：后端新增服务不修改原有 app.py 代码
- **异步处理**：长耗时任务（ASR + LLM）异步执行，前端/Coze 轮询结果
- **平台兼容**：支持直接 MP4 链接和主流视频平台（B站/抖音需 Cookie）

---

## 2. 技术栈

### 2.1 后端运行环境

| 组件 | 版本 | 说明 |
|------|------|------|
| **操作系统** | Ubuntu 22.04.3 LTS | 服务器运行环境 |
| **Python** | 3.10.12 | 所有后端服务均基于 Python 3 |
| **Flask** | 3.0.x | Web 框架，处理 HTTP 请求路由 |
| **Gunicorn** | — | WSGI 服务器（生产部署） |
| **Nginx** | 1.24.x | 反向代理 + 静态文件服务 + 路由分发 |
| **Systemd** | — | 服务守护进程管理，开机自启 |

### 2.2 视频与音频处理

| 组件 | 用途 | 说明 |
|------|------|------|
| **yt-dlp** (2026.06.09) | 视频/音频下载 | 支持 YouTube、B站、抖音等数百个平台；配置 `--cookies` 绕过反爬；`-f bestaudio/best` 优先音频流 |
| **ffmpeg** (7.0.x) | 音视频转码 | 音频提取：`-vn -acodec pcm_s16le -ar 16000 -ac 1` 转为 16kHz 单声道 PCM；视频裁剪拼接 |
| **MoviePy** | 视频编辑 | 基于 ffmpeg 的 Python 视频编辑库；`subclipped()` 片段裁剪；`concatenate_videoclips()` 拼接；`TextClip` 字幕叠加 |

### 2.3 语音识别 (ASR)

| 组件 | 用途 | 说明 |
|------|------|------|
| **腾讯云 ASR SDK** (`sdk-python`) | 语音转文字 | 引擎：`16k_zh`（中文普通话）；源类型：URL 直传；采样率 16000Hz；单声道；结果格式：`ResTextFormat=3`（带标点完整文本） |
| 密钥位置 | — | `/data/tencent_id.txt`、`/data/tencent_key.txt`，权限 600 |

**ASR 流程**：
```
音频文件 → 复制到 /data/video-output/ 供 Nginx 托管
         → 构造可访问 URL → CreateRecTask → 返回 TaskId
         → 轮询 DescribeTaskStatus (每 2 秒, 最多 2 分钟)
         → 解析 ResultDetail JSON → 提取 FinalSentence
```

### 2.4 大语言模型 (LLM)

| 组件 | 用途 | 说明 |
|------|------|------|
| **DeepSeek API** | 文案结构化整理 | 模型：`deepseek-chat`；Endpoint：`https://api.deepseek.com/v1/chat/completions` |
| **OpenAI API** | 备选 LLM | 模型：`gpt-4o`；Endpoint：`https://api.openai.com/v1/chat/completions` |
| **Anthropic API** | 备选 LLM | 模型：`claude-sonnet-4-20250514`；Endpoint：`https://api.anthropic.com/v1/messages` |

**调用方式**：纯 `requests` HTTP 请求，不依赖任何 SDK。
**Prompt 风格**：教程文章型 — 标题 → 概述 → 章节段落 → 核心要点。

### 2.5 依赖包清单

| 包名 | 用途 |
|------|------|
| `flask` | Web 框架 |
| `requests` | HTTP 客户端（下载视频、调用 LLM） |
| `gunicorn` | WSGI 生产服务器 |
| `moviepy` | 视频编辑 |
| `tencentcloud-sdk-python` | 腾讯云 ASR |
| `yt-dlp` | 跨平台视频音频下载 |
| `faster-whisper` | 本地 Whisper 语音识别（已安装，备用） |
| `ctranslate2` | faster-whisper 推理引擎 |
| `torch` | PyTorch 框架 |
| `paramiko` | 运维脚本远程执行 |

### 2.6 前端技术

| 组件 | 版本 | 说明 |
|------|------|------|
| **原生 HTML5** | — | 无框架，纯静态页面 |
| **CSS3** | — | Flexbox 布局，CSS 动画，响应式设计 |
| **原生 JavaScript (ES6+)** | — | async/await 异步控制，Fetch API 网络请求，DOM 操作 |
| **marked.js** (CDN) | 12.0.2 | 客户端 Markdown → HTML 渲染 |
| **highlight.js** (CDN) | 11.9.0 | 代码语法高亮 |

**前端页面**：
- `list.html` — 文档列表 + 搜索 + 提交 + 删除（单页面应用）
- `reader.html` — Markdown 阅读 + 原始文案切换 + 一键复制

### 2.7 集成与部署

| 组件 | 说明 |
|------|------|
| **Nginx** | 路由分发（`:8657 → :8081 → :9000/:9001`） |
| **systemd** | 服务守护和开机自启 |
| **ByteProxy CDN** | 前端 CDN 加速 |
| **SSH + paramiko** | 远程部署脚本 |

### 2.8 外部服务依赖

| 服务 | 用途 | 费用 |
|------|------|------|
| **腾讯云 ASR** | 语音转文字 | 按调用量计费 |
| **DeepSeek API** | 文案结构化整理 | API 调用计费 |
| **ByteProxy** | CDN 加速 | 按流量计费 |
| **yt-dlp** | 视频源解析下载 | 免费开源 |

## 3. 系统架构

### 2.1 整体架构图

```
┌─────────────────────────────────────────────────────────┐
│                       公网用户                          │
├─────────────────────────────────────────────────────────┤
│  Coze 工作流         Web 浏览器                         │
│  (POST/GET API)      (list.html / reader.html)          │
└──────────┬─────────────────────┬────────────────────────┘
           │                     │
           ▼                     ▼
    ┌─────────────────────────────────────────┐
    │           ByteProxy (CDN)               │
    │              :8657                       │
    └──────────────────┬──────────────────────┘
                       │
                ┌──────▼──────┐
                │  Nginx      │
                │  :8081      │
                └──┬──────┬───┘
                   │      │
           ┌───────▼──┐  ┌▼──────────┐
           │ app.py   │  │summarize.py│
           │ :9000    │  │ :9001      │
           │ 视频编辑  │  │ 学习文档   │
           │ ASR+剪辑  │  │ 转录+LLM   │
           └──────┬───┘  └─────┬───────┘
                  │            │
                  ▼            ▼
           ┌────────────────────────┐
           │   /data/video-output/  │
           │   .mp4 / .md / .txt    │
           └────────────────────────┘
```

### 2.2 请求链路

```
公网 :8657 → ByteProxy CDN → Nginx :8081
  ├─ /transcribe → app.py :9000
  ├─ /edit       → app.py :9000
  ├─ /output/    → app.py :9000 (提供静态文件)
  ├─ /summarize  → summarize.py :9001
  ├─ /list       → summarize.py :9001
  ├─ /delete     → summarize.py :9001
  └─ /list.html  → 静态页面 (nginx 直接服务)
     /reader.html
```

| 直连端口 | 说明 |
|----------|------|
| `:8696` | 直接访问 API（绕过 nginx :8081） |
| `:8698` | 备用入口 |

---

## 3. 工作流一：视频智能剪辑

### 3.1 流程

```
输入：视频 URL
  │
  ▼
下载视频 → ffmpeg 提取音频 → 腾讯云 ASR (16k_zh)
  │
  ▼
返回字幕 JSON（texts + timelines）
  │
  ▼
接收 clips[{start, end}] + subtitles → MoviePy 剪切拼接 → 添加字幕
  │
  ▼
输出：MP4 文件 URL
```

### 3.2 接口

| 端点 | 方法 | 说明 |
|------|------|------|
| `/transcribe` | POST | 下载视频 → ASR → 返回文案+时间线 |
| `/edit` | POST | 按 clips 剪切 + 字幕合成 → 输出 MP4 |

### 3.3 当前问题

剪辑节点在 Coze 工作流中**未实现真正的智能剪切**：

- **现状**：Coze 传入 `clips: [{start: 0, end: 视频全长}]`，等于全片保留未剪切
- **预期**：基于语速/停顿/关键词分析，自动选取有价值片段
- **原因**：服务端剪辑逻辑已就绪，问题是 Coze 工作流侧的编排逻辑

---

## 4. 工作流二：视频转学习文档

### 4.1 流程

```
输入：视频 URL
  │
  ├─ 直接 MP4 → requests 下载 → ffmpeg 提取 16kHz 音频
  └─ 平台 URL  → yt-dlp 仅下载音频流 → ffmpeg 转为 16kHz
        │
        ▼
  腾讯云 ASR (16k_zh) → 原始文案（逐句文本）
        │
        ▼
  DeepSeek / OpenAI / Claude API
  系统 Prompt：「教程文章型」→ 结构化 Markdown
        │
        ▼
  输出：{ title, markdown_url, title_url, texts_url }
  文件存储至 /data/video-output/{doc_id}.md
```

### 4.2 处理特性

| 特性 | 说明 |
|------|------|
| **异步处理** | POST 返回 job_id → 后台线程处理 → GET 轮询 |
| **音频优先** | 仅下载音频流（比全视频快 10 倍） |
| **文件分离** | markdown / title / texts 分别存储为独立文件 |
| **自动清理** | 处理完成后清理临时目录 |

### 4.3 Prompt 设计（教程文章型）

```
系统角色：专业学习笔记整理专家

输出结构：
  # 标题（从内容推断）
  📌 概述（3-5 句概括全文）
  ## 章节 1（连贯段落叙述）
  ## 章节 2
  ...
  🔑 核心要点（5-10 条）

处理规则：
  - 去除口头禅、重复、自我纠正
  - 保留代码、公式、数据、步骤
  - 使用 Markdown 格式，重点加粗
  - 不虚构原文没有的内容
```

### 4.4 支持的平台

| 平台 | 状态 | 条件 |
|------|------|------|
| 直接 MP4 / WebM / 直链 | ✅ 正常 | 自动检测 |
| 抖音 (Douyin) | ✅ 正常 | 需 Cookie 文件 |
| B 站 (Bilibili) | ❌ 失败 | 412，需额外 Cookie |
| YouTube | ✅ 正常 | — |
| 其他 (yt-dlp 支持) | ⚠️ 需验证 | 视反爬强度 |

---

## 5. Web 前端页面

### 5.1 文档列表页 (`/list.html`)

**功能**：
- 展示所有已生成的文档（按时间倒序）
- 输入视频 URL 直接提交生成文档
- 搜索文档标题
- 删除不需要的文档

**交互流程**：
```
页面加载 → 调用 GET /list → 展示文档卡片
  │
  ├─ 粘贴 URL → 点生成 → POST /summarize
  │  → 轮询 ready → 完成后自动刷新列表
  │
  ├─ 搜索框 → 前端过滤标题
  │
  └─ 点 🗑️ → 确认 → POST /delete → 卡片淡出
```

### 5.2 文档阅读页 (`/reader.html`)

**功能**：
- 渲染 Markdown 文档（支持表格、代码高亮）
- 显示文档元信息（字数、源文件）
- 查看原始 ASR 文案
- 一键复制 Markdown 全文
- 返回列表页

**访问方式**：
```
/reader.html?url=http://.../xxx.md         ← 直接传 markdown_url
/reader.html?url=http://.../xxx_texts.json  ← 支持 texts_url 自动关联
/reader.html?url=http://...                 ← 自动检测并跳转
```

---

## 6. API 文档

### 6.1 视频编辑 API

#### POST /transcribe

转录视频，返回文案和时间线。

**请求**：
```json
{ "video_url": "https://..." }
```

**响应**：
```json
{
  "ok": true,
  "texts": ["第一句", "第二句", ...],
  "timelines": [0.0, 2.5, ...]
}
```

#### POST /edit

按区间剪辑视频并添加字幕。

**请求**：
```json
{
  "video_url": "https://...",
  "clips": [{ "start": 0, "end": 10 }],
  "subtitles": [
    { "text": "字幕文本", "start": 0, "end": 10 }
  ],
  "bgm": "(可选) BGM 文件名"
}
```

**响应**：
```json
{
  "ok": true,
  "job_id": "xxx",
  "msg": "processing"
}
```

---

### 6.2 文档生成 API

#### POST /summarize

提交视频 URL，异步生成学习文档。

**请求**：
```json
{
  "video_url": "https://...",
  "provider": "deepseek",
  "model": "deepseek-chat",
  "language": "zh"
}
```

**参数说明**：

| 参数 | 必填 | 默认 | 说明 |
|------|------|------|------|
| `video_url` | ✅ | — | 视频地址 |
| `provider` | ❌ | `deepseek` | `deepseek` / `openai` / `claude` |
| `model` | ❌ | `deepseek-chat` | 指定模型名 |
| `language` | ❌ | `zh` | 输出语言 |

**响应**：
```json
{ "ok": true, "job_id": "xxx", "msg": "processing" }
```

#### GET /summarize/{job_id}

轮询处理状态。

**处理中**：
```json
{ "ok": true, "ready": false }
```

**完成**：
```json
{
  "ok": true,
  "ready": true,
  "title": "家园地产的兴衰",
  "markdown_url": "http://.../output/xxx.md",
  "title_url": "http://.../output/xxx_title.txt",
  "texts_url": "http://.../output/xxx_texts.json"
}
```

**失败**：
```json
{ "ok": false, "ready": true, "error": "错误描述" }
```

---

### 6.3 文档管理 API

#### GET /list

获取文档列表，按时间倒序。

**响应**：
```json
{
  "ok": true,
  "count": 10,
  "docs": [
    {
      "id": "840bec8b...",
      "title": "视频标题",
      "markdown_url": "http://.../xx.md",
      "title_url": "http://.../xx_title.txt",
      "texts_url": "http://.../xx_texts.json",
      "created": 1781527408.6
    }
  ]
}
```

#### POST /delete

删除文档及相关文件。

**请求**：
```json
{ "id": "840bec8b..." }
```

**响应**：
```json
{
  "ok": true,
  "id": "840bec8b...",
  "deleted": [".md", "_title.txt", "_texts.json"],
  "not_found": []
}
```

---

## 7. 部署架构

### 7.1 服务管理

| 服务 | 启动方式 | 端口 | 守护 |
|------|----------|------|------|
| video-editor | systemd | 9000 | `video-editor.service` |
| summarize | systemd | 9001 | `summarize.service` |
| Nginx | systemd | 8081/8696/8698 | `nginx.service` |

### 7.2 代码文件

```
/opt/video-editor/
  ├── app.py        → Flask 服务（视频编辑 + ASR），端口 9000
  ├── summarize.py  → Flask 服务（学习文档），端口 9001
  └── requirements.txt

/etc/nginx/sites-enabled/
  ├── aipinpin      → 主站配置（:8081，含 API 路由）
  └── direct-access → 直连配置（:8696）

/etc/systemd/system/
  ├── video-editor.service
  └── summarize.service
```

### 7.3 数据存储

```
/data/
  ├── video-output/    → 所有输出文件
  │   ├── xxx.mp4      → 视频文件
  │   ├── xxx.wav      → 音频文件
  │   ├── xxx.md       → 学习文档
  │   ├── xxx_title.txt  → 标题
  │   └── xxx_texts.json  → 原始文案
  ├── tencent_id.txt   → 腾讯云 API 密钥
  ├── tencent_key.txt
  ├── openai_key.txt   → LLM API 密钥（也用于 DeepSeek）
  ├── claude_key.txt
  └── douyin_cookies.txt  → 抖音 Cookie
```

### 7.4 部署链路

```
文件修改 → 上传到服务器 → sudo systemctl restart summarize.service
页面修改 → 上传到 /tmp → sudo cp 到 /var/www/aipinpin/官网/
nginx 修改 → sudo nginx -t → sudo systemctl reload nginx
```

---

## 8. 服务器资源清单

| 资源 | 规格 |
|------|------|
| IP | 58.213.152.154 |
| SSH | 端口 8695，用户 cai |
| OS | Ubuntu 22.04 |
| CPU | 2 核 |
| 内存 | 7.8G（1.6G 已用，5.9G 可用） |
| 系统盘 / | 49G（36G 已用，11G 可用） |
| 数据盘 /data | 98G（6.6G 已用，87G 可用） |
| 运行时间 | 31 天 |
| CPU 负载 | 0.02（空闲 94%） |

---

## 9. 已知问题与待办

### 9.1 现有问题

| 问题 | 严重度 | 说明 |
|------|--------|------|
| B站 412 反爬 | 🔴 中 | yt-dlp 需要 B站 Cookie |
| 视频编辑剪辑逻辑在 Coze 侧 | 🟡 高 | 服务端已就绪，Coze 工作流未配置智能选段 |
| /data/bgm/ 不存在 | 🟢 低 | /edit 的 BGM 功能不可用 |
| 磁盘空间 | 🟢 低 | 系统盘 77%，数据盘 8% |

### 9.2 待完善

- 添加 B站 Cookie 支持（用户从浏览器导出 cookies.txt）
- 优化视频编辑的智能剪辑逻辑（Coze 工作流侧）
- 添加 BGM 支持
- 支持更多视频平台（西瓜视频、快手等）
- 添加文档导出功能（Word/PDF）
