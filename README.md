# Video Workflow — 视频优化工作流

将网络视频自动转化为高质量学习文档。支持语音识别 + LLM 智能整理。

## 功能

- 🎬 **视频转文档** — 输入视频 URL → ASR 转文字 → LLM 整理 → 输出结构化 Markdown
- 📚 **文档管理** — 列表页搜索、标签筛选、删除
- 📖 **文档阅读** — Markdown 渲染、代码高亮、原始文案查看
- 🏷️ **自动标签** — LLM 自动分类（大类 + 小类）
- ⚡ **异步处理** — 提交后轮询，不阻塞

## 快速开始

### 提交视频

```bash
curl -X POST http://www.aipinpin.cn:8657/summarize \
  -H "Content-Type: application/json" \
  -d '{"video_url": "https://example.com/video.mp4", "provider": "deepseek"}'
# → {"ok": true, "job_id": "abc123..."}

# 轮询
curl http://www.aipinpin.cn:8657/summarize/abc123...
# → {"ok": true, "ready": true, "title": "...", "markdown_url": "..."}
```

### 查看文档

- 📚 列表页：http://www.aipinpin.cn:8657/list.html
- 📖 阅读器：http://www.aipinpin.cn:8657/reader.html?url=文档URL

## 技术栈

| 组件 | 用途 |
|------|------|
| Python + Flask | 后端服务 |
| 腾讯云 ASR (16k_zh) | 语音转文字 |
| DeepSeek / OpenAI / Claude API | 文案结构化 |
| yt-dlp + ffmpeg | 视频音频下载提取 |
| 原生 HTML/CSS/JS + marked.js + highlight.js | 前端页面 |
| Nginx + systemd | 部署守护 |

## 项目文件

```
├── summarize.py          # Flask 服务（核心）
├── list.html             # 文档列表页
├── reader.html           # Markdown 阅读器
├── douyin_list.py        # 抖音视频列表提取工具
├── PRD.md                # 产品需求文档
├── AGENTS.md             # AI Agent 工作指南
├── coze-summarize-workflow.md  # Coze 工作流配置
└── .gitignore
```

## 支持的视频源

- ✅ 直接 MP4 / WebM 链接
- ✅ 抖音单视频（需 Cookie）
- ✅ YouTube
- ✅ yt-dlp 支持的其他平台

## License

MIT
