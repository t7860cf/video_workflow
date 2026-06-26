# Coze 工作流：视频转学习文档

## 工作流节点

```
┌─────────────────┐
│  开始节点        │  video_url: string
└────────┬────────┘
         │
         ▼
┌────────────────────────────────┐
│  HTTP1: POST /summarize        │
│  Body: {video_url, provider}   │
│  → 提取: job_id               │
└────────┬───────────────────────┘
         │
         ▼
   ┌──────────────────────┐
   │  循环节点             │
   │                      │
   │  HTTP2:              │
   │  GET /summarize/{job_id}
   │  → 提取: ready       │
   │                      │
   │  ready == true ?     │
   │   否 → sleep 5s 继续  │
   │   是 → 跳出循环       │
   └──┬───────────────────┘
      │
      ▼
┌────────────────────────────────┐
│  HTTP3: GET /summarize/{job_id} │  ← 出循环后，调同一个接口
│  → 拿到完整 JSON               │
└────────┬───────────────────────┘
         │
         ▼
┌────────────────────────────────┐
│  解析节点 (JavaScript)          │  ← 解析 JSON，提取所有字段
│  → title, markdown_url,        │
│    title_url, texts_url        │
└────────┬───────────────────────┘
         │
         ▼  (可选，按需)
┌────────────────────────────────┐
│  HTTP4: GET {{markdown_url}}    │  获取完整文档
└────────┬───────────────────────┘
         │
         ▼
┌─────────────────┐
│  结束节点        │
│  输出: title,    │
│  markdown, 等   │
└─────────────────┘
```

---

## 各节点详解

### 1. 开始节点
| 变量 | 类型 | 说明 |
|------|------|------|
| `video_url` | string | 必填 |

### 2. HTTP1 — 提交任务
- **方法**: POST
- **URL**: `http://www.aipinpin.cn:8657/summarize`
- **Content-Type**: `application/json`
- **Body**:
```json
{
  "video_url": "{{video_url}}",
  "provider": "deepseek",
  "language": "zh"
}
```
- **提取变量**: `job_id` ← `response.body.job_id`

### 3. 循环 — 只做 ready 判断
- **循环条件**: `ready != true`
- **每次间隔**: 5 秒
- **最大次数**: 60

**HTTP2** (循环体内唯一操作):
- **方法**: GET
- **URL**: `http://www.aipinpin.cn:8657/summarize/{{job_id}}`
- **提取变量**: `ready` ← `response.body.ready`

> 循环体不做任何其他事，不解析任何其他字段。

### 4. HTTP3 — 出循环后，再调一次拿全量
循环退出说明 `ready == true`，此时**再次请求同一个接口**，拿到完整 JSON。

- **方法**: GET
- **URL**: `http://www.aipinpin.cn:8657/summarize/{{job_id}}`
- **输出**: 把整个 `response.body` 传给下一个节点

### 5. 解析节点 — 从 JSON 提取所有字段
HTTP3 返回完整 JSON，用这个节点一次性解析所有字段：

```
节点类型: Python 代码节点
输入: http3Response (HTTP3 的完整响应)
```

```python
import json

# ============================================================
# 解析节点：从 GET /summarize/{job_id} 的返回中提取所有字段
# ============================================================

body = json.loads(http3Response.body)

# 检查是否失败
if not body.get("ok"):
    raise Exception(body.get("error", "处理失败"))

# 提取所有字段
title        = body["title"]         # "家园地产的兴衰：泰兴楼市的一个缩影"
markdown_url = body["markdown_url"]  # "http://.../xxx.md"
title_url    = body["title_url"]     # "http://.../xxx_title.txt"
texts_url    = body["texts_url"]     # "http://.../xxx_texts.json"

# 输出到下游节点
return {
    "title":        title,
    "markdown_url": markdown_url,
    "title_url":    title_url,
    "texts_url":    texts_url,
}
```

**输出变量**（供下游节点使用）：
| 变量 | 类型 | 说明 |
|------|------|------|
| `title` | string | 视频标题 |
| `markdown_url` | string | 结构化文档 URL |
| `title_url` | string | 标题文件 URL |
| `texts_url` | string | 原始文案 JSON URL |

### 6. HTTP4 — 获取 Markdown 文档
`title` 在解析节点中已拿到。如果需要完整文档内容：

- **方法**: GET
- **URL**: `{{markdown_url}}`
- **提取**: `markdown` ← `response.body`（整个响应体就是 markdown 文本）

### 7. 结束节点
| 输出 | 来源 | 说明 |
|------|------|------|
| `title` | 解析节点 | 视频标题 |
| `markdown_url` | 解析节点 | 文档文件地址 |
| `markdown` | HTTP4 | 完整文档内容 |

---

## API 响应格式

### 处理中（循环内）
```json
{ "ok": true, "ready": false }
```

### 完成（循环外）
```json
{
  "ok": true,
  "ready": true,
  "title": "家园地产的兴衰",
  "markdown_url": "http://www.aipinpin.cn:8657/output/abc.md",
  "title_url": "http://www.aipinpin.cn:8657/output/abc_title.txt",
  "texts_url": "http://www.aipinpin.cn:8657/output/abc_texts.json"
}
```

### 失败
```json
{ "ok": false, "ready": true, "error": "错误信息" }
```

---

## 各节点代码（Python）

### HTTP1: 提交任务 → 提取 job_id
```python
import json
body = json.loads(http1Response.body)
job_id = body["job_id"]
```

### HTTP2: 循环体内 → 只取 ready
```python
import json
body = json.loads(http2Response.body)
ready = body["ready"]
# ready == True  → 退出循环
# ready == False → 继续循环
```

### HTTP3 + 解析节点: 出循环后 → 一次性提取所有字段
```python
import json

body = json.loads(http3Response.body)

# 检查是否失败
if not body.get("ok"):
    raise Exception(body.get("error", "处理失败"))

# 提取所有字段
title        = body["title"]         # "家园地产的兴衰"
markdown_url = body["markdown_url"]  # "http://.../xxx.md"
title_url    = body["title_url"]     # "http://.../xxx_title.txt"
texts_url    = body["texts_url"]     # "http://.../xxx_texts.json"

# 输出到下游节点
return {
    "title":        title,
    "markdown_url": markdown_url,
    "title_url":    title_url,
    "texts_url":    texts_url,
}
```

### HTTP4: 获取 Markdown 全文
```python
markdown = http4Response.body  # 完整的 # 标题\n\n## 章节... 文本
```

---

## 测试命令

```bash
# 1. 提交
job_id=$(curl -s -X POST http://www.aipinpin.cn:8657/summarize \
  -H "Content-Type: application/json" \
  -d '{"video_url":"URL","provider":"deepseek"}' | grep -o '"job_id":"[^"]*"' | cut -d'"' -f4)

# 2. 轮询
while true; do
  ready=$(curl -s http://www.aipinpin.cn:8657/summarize/$job_id | grep -o '"ready":[^,}]*')
  echo "$ready" | grep -q true && break
  sleep 5
done

# 3. 循环外：再调一次拿全量
curl -s http://www.aipinpin.cn:8657/summarize/$job_id
```
