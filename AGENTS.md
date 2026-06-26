# Coze 视频优化工作流

## 项目概述
在 Coze 平台上搭建的视频优化工作流。

## 工作流 1：视频智能剪辑

### 流程
1. 输入：网络视频 URL
2. ASR 提取音频
3. 剪辑（❌ 当前问题所在）
4. 添加字幕
5. 输出：新视频 URL

### 当前问题
- **剪辑节点**没有做好：期望是智能剪辑，实际是全视频添加未删减字幕直接返回

### 目标
- 实现真正的智能视频剪辑逻辑
- 可能需要研究 Coze 平台剪辑节点的能力边界

## 工作流 2：视频转学习文档 🆕

### 流程
```
输入 video_url
  → POST /summarize  (返回 job_id)
  → 轮询 GET /summarize/{job_id}
  → 返回 { title, markdown, texts }
```

### 服务器端点
| 端点 | 方法 | 说明 |
|------|------|------|
| `/summarize` | POST | 提交视频 URL，返回 job_id |
| `/summarize/<job_id>` | GET | 轮询结果，ready=true 时返回 markdown |

### 参数 (POST)
| 参数 | 必填 | 默认值 | 说明 |
|------|------|--------|------|
| `video_url` | ✅ | — | 视频地址 |
| `provider` | ❌ | `openai` | `openai` 或 `claude` |
| `model` | ❌ | `gpt-4o` / `claude-sonnet-4-20250514` | 模型名 |
| `language` | ❌ | `zh` | 输出语言 |

### 后台处理
1. yt-dlp 仅下载音频流（~30MB，比全视频快 10 倍）
2. 腾讯云 ASR (16k_zh) 语音转文字
3. 调用 OpenAI/Claude API 整理为教程文章型 Markdown
4. 自动清理临时文件

## 服务器相关资源

| 资源 | 详情 |
|------|------|
| 服务器 | 58.213.152.154，Ubuntu 22.04，2核 7.8G 内存 |
| 外部入口 | `http://www.aipinpin.cn:8657/transcribe` 和 `/edit` |
| 内部路径 | 公网 :8657 → 内网 Nginx :8081 → 127.0.0.1:9000 (Video Editor) |
| 直连端口 | `:8696/transcribe` `:8696/edit` `:8698/` |
| 服务 | `/opt/video-editor/app.py` — Flask + MoviePy + 腾讯云 ASR |
| 🆕 新服务 | `/opt/video-editor/summarize.py` — Flask :9001，视频转学习文档 |
| 服务管理 | systemd: `video-editor.service` + `summarize.service`，开机自启 |
| 输出目录 | `/data/video-output/` (已有 ~44 个文件/6.4G) |
| 依赖 | faster-whisper, moviepy, tencentcloud-sdk, ctranslate2, torch, yt-dlp |
| ASR | 腾讯云 ASR (16k_zh)，密钥在 `/data/tencent_*.txt` (600) |
| 🆕 LLM Key | `/data/openai_key.txt` `/data/claude_key.txt` (600) — 需填入实际 key |
| 视频处理 | 每次请求在 /tmp 创建临时目录处理 → 已加修复清理 |

---

## 行为准则 (Karpathy Guidelines)
- 编码前思考、简洁优先、精准修改、目标驱动执行
