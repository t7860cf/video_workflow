"""
Video Summarize Service — 学习视频 → 结构化文档
独立服务，端口 9001，不修改 app.py
"""
import json
import os
import shutil
import subprocess
import tempfile
import uuid
import time
import threading
import requests
from flask import Flask, request, jsonify

app = Flask(__name__)
OUTPUT_DIR = "/data/video-output"
os.makedirs(OUTPUT_DIR, exist_ok=True)

# ---------- job store ----------
_jobs = {}
_jobs_lock = threading.Lock()

# ---------- config paths ----------
TENCENT_ID_FILE = "/data/tencent_id.txt"
TENCENT_KEY_FILE = "/data/tencent_key.txt"
OPENAI_KEY_FILE = "/data/openai_key.txt"
CLAUDE_KEY_FILE = "/data/claude_key.txt"
DEEPSEEK_KEY_FILE = "/data/openai_key.txt"  # DeepSeek 复用同一 key 文件

# LLM endpoint mapping
LLM_BASE_URL = {
    "openai": "https://api.openai.com",
    "deepseek": "https://api.deepseek.com",
}


# ============================================================
#  Step 1: Download audio only (yt-dlp)
# ============================================================

def _find_ytdlp():
    """Locate yt-dlp binary."""
    for p in ("yt-dlp", "/home/cai/.local/bin/yt-dlp", "/usr/local/bin/yt-dlp", "/usr/bin/yt-dlp"):
        if shutil.which(p):
            return p
    # Fallback
    if os.path.exists("/home/cai/.local/bin/yt-dlp"):
        return "/home/cai/.local/bin/yt-dlp"
    return "yt-dlp"


def download_audio(url, output_dir):
    """Download audio from video URL. Uses yt-dlp for platform URLs, direct download for raw MP4."""
    out_path = os.path.join(output_dir, "audio.wav")

    # If it's a direct media URL, just download and extract audio with ffmpeg
    if url.lower().endswith((".mp4", ".webm", ".mkv", ".avi", ".mov", ".flv")):
        video_path = os.path.join(output_dir, "input_video")
        # Download with requests
        headers = {"User-Agent": "Mozilla/5.0"}
        r = requests.get(url, stream=True, timeout=300, headers=headers)
        r.raise_for_status()
        with open(video_path, "wb") as f:
            for chunk in r.iter_content(8192):
                f.write(chunk)
        # Extract audio with ffmpeg
        subprocess.run([
            "ffmpeg", "-y", "-i", video_path,
            "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1",
            out_path,
        ], check=True, capture_output=True, timeout=120)
        return out_path

    # Otherwise use yt-dlp for platform URLs (B站, YouTube, etc.)
    raw_path = os.path.join(output_dir, "audio_raw.wav")
    yt_dlp = _find_ytdlp()
    # Build platform-specific headers
    extra_args = []
    if "bilibili.com" in url or "b23.tv" in url:
        extra_args += ["--add-header", "Referer:https://www.bilibili.com/"]
    elif "douyin.com" in url:
        extra_args += ["--add-header", "Referer:https://www.douyin.com/"]

    cmd = [
        yt_dlp,
        "-f", "bestaudio/best",
        "--extract-audio",
        "--audio-format", "wav",
        "-o", raw_path,
        "--no-playlist",
        "--socket-timeout", "30",
        "--user-agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        "--cookies", "/data/douyin_cookies.txt",
    ] + extra_args + [
        url,
    ]
    result = subprocess.run(cmd, check=False, capture_output=True, timeout=300, text=True)
    if result.returncode != 0:
        err_msg = result.stderr.strip() or result.stdout.strip()
        # Extract just the last meaningful error line
        for line in err_msg.split("\n"):
            if line.startswith("ERROR:"):
                raise RuntimeError(line.strip())
        raise RuntimeError(f"下载失败，Cookie 可能已过期，请更新")

    # Find downloaded file (yt-dlp might rename it)
    wavs = [f for f in os.listdir(output_dir) if f.endswith(".wav")]
    if not wavs:
        raise FileNotFoundError("yt-dlp did not produce audio file")
    downloaded = os.path.join(output_dir, wavs[0])

    # Convert to 16kHz mono for Tencent Cloud ASR
    subprocess.run([
        "ffmpeg", "-y", "-i", downloaded,
        "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1",
        out_path,
    ], check=True, capture_output=True, timeout=120)

    return out_path


# ============================================================
#  Step 2: Tencent Cloud ASR (same logic as app.py)
# ============================================================

def get_asr_client():
    from tencentcloud.common import credential
    from tencentcloud.asr.v20190614 import asr_client

    with open(TENCENT_ID_FILE) as f:
        sid = f.read().strip()
    with open(TENCENT_KEY_FILE) as f:
        skey = f.read().strip()
    cred = credential.Credential(sid, skey)
    return asr_client.AsrClient(cred, "ap-guangzhou")


def transcribe_audio(audio_path, host_header):
    """Send audio to Tencent Cloud ASR, return list of text sentences."""
    from tencentcloud.asr.v20190614 import models
    from tencentcloud.common.exception.tencent_cloud_sdk_exception import TencentCloudSDKException

    # Move to served location
    audio_id = uuid.uuid4().hex
    served_path = os.path.join(OUTPUT_DIR, audio_id + ".wav")
    shutil.copy(audio_path, served_path)

    host = host_header or "www.aipinpin.cn:8657"
    audio_url = f"http://{host}/output/{audio_id}.wav"

    client = get_asr_client()
    req = models.CreateRecTaskRequest()
    req.EngineModelType = "16k_zh"
    req.ChannelNum = 1
    req.ResTextFormat = 3
    req.SourceType = 0
    req.Url = audio_url

    resp = client.CreateRecTask(req)
    task_id = resp.Data.TaskId

    texts = []
    for _ in range(60):
        time.sleep(2)
        from tencentcloud.asr.v20190614 import models as m2
        sr = m2.DescribeTaskStatusRequest()
        sr.TaskId = task_id
        sr_resp = client.DescribeTaskStatus(sr)

        if sr_resp.Data.StatusStr == "success":
            detail = sr_resp.Data.ResultDetail
            if detail:
                sentences = json.loads(str(detail))
                for sent in sentences:
                    t = sent.get("FinalSentence", "").strip()
                    if t and len(t) >= 2:
                        texts.append(t)
            return texts

        if sr_resp.Data.StatusStr in ("failed", "error"):
            raise RuntimeError(f"ASR failed: {sr_resp.Data.ErrorMsg}")

    raise TimeoutError("ASR timed out")


# ============================================================
#  Step 3: LLM call (OpenAI / Anthropic, raw HTTP)
# ============================================================

def load_llm_key(provider):
    """Load API key from file."""
    key_map = {"openai": OPENAI_KEY_FILE, "deepseek": DEEPSEEK_KEY_FILE, "claude": CLAUDE_KEY_FILE}
    key_file = key_map.get(provider, OPENAI_KEY_FILE)
    if os.path.exists(key_file):
        with open(key_file) as f:
            return f.read().strip()
    return ""


def build_system_prompt(language):
    """Tutorial-article style system prompt."""
    if language == "zh":
        return (
            "你是一名专业的学习笔记整理专家。你的任务是将视频口播的语音转文字稿，"
            "整理成一篇结构清晰、易于阅读的教程文章。\n\n"
            "要求：\n"
            "1. 根据内容推断一个准确简洁的标题（用 # 开头）。\n"
            "2. 在标题下方写一个「📌 概述」段落（3-5 句话概括全文）。\n"
            "3. 按主题逻辑将内容分为 3-8 个章节（用 ## 开头），章节标题要有信息量。\n"
            "4. 每个章节写成连贯的段落叙述，不是零散的要点列表。\n"
            "5. 去除口播中的口头禅、重复、卡顿和自我纠正，保留所有实质内容。\n"
            "6. 如果原文包含代码、公式、数据、步骤，必须完整准确地保留。\n"
            "7. 文末加一个「🔑 核心要点」章节，列出 5-10 条关键结论。\n"
            "8. 整体使用 Markdown 格式，适当使用 **加粗** 强调重点。\n"
            "9. 不要虚构原文没有的内容，不要添加客套话。\n"
            "10. 直接输出正文，不要写'以下是整理后的文章'之类的引导语。\n"
            "11. 在文章最后一行，单独写：`标签：大类, 小类`。大类只能选「AI」或「人性」，小类要准确具体（如 LLM, agent, harness, mcp 等）。格式示例：`标签：AI, agent` 或 `标签：人性, 综合`。"
        )
    else:
        return (
            "You are a professional learning-note organizer. Your task is to convert "
            "a video transcript into a well-structured, readable tutorial article.\n\n"
            "Requirements:\n"
            "1. Infer an accurate, concise title (use # heading).\n"
            "2. Write a 'Overview' paragraph (3-5 sentences) below the title.\n"
            "3. Divide content into 3-8 chapters by topic (use ## headings).\n"
            "4. Write each chapter as flowing paragraphs, not bullet points.\n"
            "5. Remove filler words, repetitions, stutters; keep all substantive content.\n"
            "6. Preserve code, formulas, data, and steps exactly.\n"
            "7. Add a 'Key Takeaways' section at the end with 5-10 bullet points.\n"
            "8. Use Markdown formatting; use **bold** for emphasis.\n"
            "9. Do not fabricate content or add pleasantries.\n"
            "10. Output the article directly without introductory phrases.\n"
            "11. At the very end of the article, add a line: `Tags: category, subcategory` (one broad category + one specific subcategory, e.g. \"Programming, Python Basics\" or \"Finance, Stock Analysis\")."
        )


def call_llm(provider, model, api_key, system_prompt, user_prompt):
    """Call LLM API via raw HTTP. Returns generated text."""
    if provider in ("openai", "deepseek"):
        base_url = LLM_BASE_URL.get(provider, "https://api.openai.com")
        return _call_openai_compat(base_url, model, api_key, system_prompt, user_prompt)
    elif provider == "claude":
        return _call_claude(model, api_key, system_prompt, user_prompt)
    else:
        raise ValueError(f"Unknown provider: {provider}")


def _call_openai_compat(base_url, model, api_key, system_prompt, user_prompt):
    resp = requests.post(
        f"{base_url}/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.7,
            "max_tokens": 16000,
        },
        timeout=180,
    )
    resp.raise_for_status()
    data = resp.json()
    return data["choices"][0]["message"]["content"]


def _call_claude(model, api_key, system_prompt, user_prompt):
    resp = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        },
        json={
            "model": model,
            "max_tokens": 16000,
            "system": system_prompt,
            "messages": [
                {"role": "user", "content": user_prompt},
            ],
        },
        timeout=180,
    )
    resp.raise_for_status()
    data = resp.json()
    return data["content"][0]["text"]


# ============================================================
#  Routes
# ============================================================

@app.route("/summarize", methods=["POST"])
def summarize_start():
    data = request.get_json(silent=True) or {}
    video_url = data.get("video_url", "").strip()
    if not video_url:
        return jsonify({"ok": False, "error": "missing video_url"}), 400

    provider = data.get("provider", "openai").lower()
    if provider not in ("openai", "claude", "deepseek"):
        return jsonify({"ok": False, "error": "provider must be 'openai', 'claude', or 'deepseek'"}), 400

    model = data.get("model", "").strip()
    if not model:
        if provider == "openai":
            model = "gpt-4o"
        elif provider == "deepseek":
            model = "deepseek-chat"
        else:
            model = "claude-sonnet-4-20250514"

    language = data.get("language", "zh")

    api_key = data.get("api_key", "").strip()
    if not api_key:
        api_key = load_llm_key(provider)
    if not api_key:
        return jsonify({"ok": False, "error": f"missing api_key for {provider}"}), 400

    job_id = uuid.uuid4().hex
    host_header = request.headers.get("Host", "")

    with _jobs_lock:
        _jobs[job_id] = None

    def process():
        result = _process_one_video(video_url, host_header, provider, model, api_key, language)
        with _jobs_lock:
            _jobs[job_id] = result
            _jobs[job_id]["ready"] = True

    t = threading.Thread(target=process, daemon=True)
    t.start()

    return jsonify({"ok": True, "job_id": job_id, "msg": "processing"})


@app.route("/summarize/<job_id>", methods=["GET"])
def summarize_poll(job_id):
    with _jobs_lock:
        job = _jobs.get(job_id)
    if job is None:
        return jsonify({"ok": True, "ready": False})
    return jsonify(job)


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"ok": True, "service": "summarize"})


@app.route("/list", methods=["GET"])
def list_docs():
    """List all summarized documents, newest first."""
    docs = []
    for f in os.listdir(OUTPUT_DIR):
        if f.endswith(".md") and not f.endswith("_texts.json"):
            doc_id = f[:-3]  # remove .md
            md_path = os.path.join(OUTPUT_DIR, f)
            title_path = os.path.join(OUTPUT_DIR, doc_id + "_title.txt")

            title = doc_id
            if os.path.exists(title_path):
                with open(title_path, encoding="utf-8") as tf:
                    title = tf.read().strip()

            # Read tags
            tags_path = os.path.join(OUTPUT_DIR, doc_id + "_tags.txt")
            tags = []
            if os.path.exists(tags_path):
                with open(tags_path, encoding="utf-8") as tgf:
                    raw = tgf.read().strip()
                    tags = [t.strip() for t in raw.replace("、", ",").split(",") if t.strip()]

            mtime = os.path.getmtime(md_path)
            docs.append({
                "id": doc_id,
                "title": title,
                "tags": tags,
                "markdown_url": f"http://www.aipinpin.cn:8657/output/{f}",
                "title_url": f"http://www.aipinpin.cn:8657/output/{doc_id}_title.txt",
                "texts_url": f"http://www.aipinpin.cn:8657/output/{doc_id}_texts.json" if os.path.exists(os.path.join(OUTPUT_DIR, f"{doc_id}_texts.json")) else None,
                "created": mtime,
            })

    docs.sort(key=lambda d: d["created"], reverse=True)
    return jsonify({"ok": True, "count": len(docs), "docs": docs})


@app.route("/delete", methods=["POST"])
def delete_doc():
    """Delete a document and all its associated files."""
    data = request.get_json(silent=True) or {}
    doc_id = data.get("id", "").strip()
    if not doc_id:
        return jsonify({"ok": False, "error": "missing id"}), 400

    # Sanitize: only allow hex characters (prevent path traversal)
    if not doc_id.replace("-", "").isalnum():
        return jsonify({"ok": False, "error": "invalid id"}), 400

    deleted = []
    not_found = []
    for suffix in [".md", "_title.txt", "_texts.json"]:
        path = os.path.join(OUTPUT_DIR, doc_id + suffix)
        if os.path.exists(path):
            os.remove(path)
            deleted.append(suffix)
        else:
            not_found.append(suffix)

    return jsonify({
        "ok": True,
        "id": doc_id,
        "deleted": deleted,
        "not_found": not_found,
    })


# ============================================================
#  Batch: batch process multiple videos from an author
# ============================================================

_batch_jobs = {}
_batch_lock = threading.Lock()


def _process_one_video(video_url, host_header, provider, model, api_key, language):
    """Process a single video through the full summarize pipeline.
    Returns dict with ok, title, markdown_url, title_url, texts_url, or ok=False, error=...
    """
    work_dir = tempfile.mkdtemp()
    try:
        app.logger.info(f"Downloading audio from: {video_url}")
        audio_path = download_audio(video_url, work_dir)

        app.logger.info(f"Transcribing audio: {audio_path}")
        texts = transcribe_audio(audio_path, host_header)
        if not texts:
            raise RuntimeError("No text recognized from audio")
        full_text = "\n".join(texts)

        app.logger.info(f"Calling {provider}/{model} (input {len(full_text)} chars)")
        system_prompt = build_system_prompt(language)
        markdown = call_llm(provider, model, api_key, system_prompt, full_text)

        title = "学习笔记"
        for line in markdown.split("\n"):
            line = line.strip()
            if line.startswith("# ") and not line.startswith("## "):
                title = line[2:].strip()
                break

        # Extract tags from the last line (格式：标签：xxx, xxx 或 Tags: xxx, xxx)
        tags = []
        md_lines = markdown.strip().split("\n")
        last_line = md_lines[-1].strip() if md_lines else ""
        for prefix in ("标签：", "标签:", "Tags:", "Tags："):
            if last_line.startswith(prefix):
                raw = last_line[len(prefix):].strip()
                tags = [t.strip() for t in raw.replace("、", ",").split(",") if t.strip()]
                break

        doc_id = uuid.uuid4().hex
        md_path = os.path.join(OUTPUT_DIR, doc_id + ".md")
        title_path = os.path.join(OUTPUT_DIR, doc_id + "_title.txt")
        texts_path = os.path.join(OUTPUT_DIR, doc_id + "_texts.json")
        tags_path = os.path.join(OUTPUT_DIR, doc_id + "_tags.txt")
        with open(md_path, "w", encoding="utf-8") as f:
            f.write(markdown)
        with open(title_path, "w", encoding="utf-8") as f:
            f.write(title)
        with open(texts_path, "w", encoding="utf-8") as f:
            json.dump(texts, f, ensure_ascii=False)
        with open(tags_path, "w", encoding="utf-8") as f:
            f.write(",".join(tags))
        for p in [md_path, title_path, texts_path, tags_path]:
            os.chmod(p, 0o644)

        host_url = f"http://{host_header}" if host_header else "http://www.aipinpin.cn:8657"

        return {
            "ok": True,
            "title": title,
            "tags": tags,
            "markdown_url": f"{host_url}/output/{doc_id}.md",
            "title_url": f"{host_url}/output/{doc_id}_title.txt",
            "texts_url": f"{host_url}/output/{doc_id}_texts.json",
            "tags_url": f"{host_url}/output/{doc_id}_tags.txt",
        }
    except Exception as e:
        app.logger.error(f"Process video {video_url} error: {e}")
        return {"ok": False, "error": str(e), "video_url": video_url}
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


@app.route("/batch", methods=["POST"])
def batch_start():
    """Start batch processing of all videos from a Douyin/other author page."""
    data = request.get_json(silent=True) or {}
    author_url = data.get("author_url", "").strip()
    if not author_url:
        return jsonify({"ok": False, "error": "missing author_url"}), 400

    count = int(data.get("count", 10))
    if count < 1 or count > 200:
        return jsonify({"ok": False, "error": "count must be 1-200"}), 400

    provider = data.get("provider", "deepseek").lower()
    if provider not in ("openai", "claude", "deepseek"):
        return jsonify({"ok": False, "error": "invalid provider"}), 400

    model = data.get("model", "").strip()
    if not model:
        model = "gpt-4o" if provider == "openai" else "deepseek-chat" if provider == "deepseek" else "claude-sonnet-4-20250514"

    language = data.get("language", "zh")
    api_key = data.get("api_key", "").strip()
    if not api_key:
        api_key = load_llm_key(provider)
    if not api_key:
        return jsonify({"ok": False, "error": f"missing api_key for {provider}"}), 400

    batch_id = uuid.uuid4().hex
    host_header = request.headers.get("Host", "")

    with _batch_lock:
        _batch_jobs[batch_id] = {
            "status": "listing",
            "total": 0,
            "completed": 0,
            "failed": 0,
            "current": "正在获取视频列表...",
            "videos": [],
            "results": [],
            "ok": None,
        }

    def run_batch():
        try:
            # Step 1: List videos via yt-dlp
            app.logger.info(f"[batch {batch_id}] Listing videos from: {author_url}")
            yt = _find_ytdlp()
            list_cmd = [
                yt, "--flat-playlist", "--dump-json",
                "--playlist-end", str(count),
                "--socket-timeout", "30",
                "--user-agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "--cookies", "/data/douyin_cookies.txt",
            ]
            # Platform-specific referer
            if "douyin.com" in author_url:
                list_cmd += ["--add-header", "Referer:https://www.douyin.com/"]
            elif "bilibili.com" in author_url or "b23.tv" in author_url:
                list_cmd += ["--add-header", "Referer:https://www.bilibili.com/"]
            list_cmd += [author_url]

            result = subprocess.run(list_cmd, capture_output=True, timeout=60, text=True)
            if result.returncode != 0 and not result.stdout:
                raise RuntimeError(f"yt-dlp list failed: {result.stderr.strip() or result.stdout.strip()}")

            videos = []
            for line in result.stdout.strip().split("\n"):
                if not line.strip():
                    continue
                try:
                    info = json.loads(line)
                    url = info.get("url") or info.get("webpage_url") or ""
                    title = info.get("title") or info.get("fulltitle") or "未知标题"
                    if url:
                        # Make full URL if it's just an ID
                        if url.startswith("http"):
                            full_url = url
                        elif url.startswith("/"):
                            full_url = "https://www.douyin.com" + url
                        else:
                            continue
                        videos.append({"url": full_url, "title": title})
                except (json.JSONDecodeError, KeyError):
                    continue

            if not videos:
                raise RuntimeError("未找到任何视频，请检查作者主页链接是否正确")

            # Truncate to requested count
            videos = videos[:count]

            with _batch_lock:
                _batch_jobs[batch_id]["status"] = "running"
                _batch_jobs[batch_id]["total"] = len(videos)
                _batch_jobs[batch_id]["videos"] = videos

            # Step 2: Process each video
            for i, v in enumerate(videos):
                with _batch_lock:
                    job = _batch_jobs[batch_id]
                    job["current"] = f"[{i+1}/{len(videos)}] {v['title'][:40]}"

                app.logger.info(f"[batch {batch_id}] [{i+1}/{len(videos)}] {v['url']}")
                result = _process_one_video(v["url"], host_header, provider, model, api_key, language)

                with _batch_lock:
                    job = _batch_jobs[batch_id]
                    job["results"].append({
                        "video_title": v["title"],
                        "video_url": v["url"],
                        "doc_title": result.get("title", ""),
                        "markdown_url": result.get("markdown_url", ""),
                        "ok": result.get("ok", False),
                        "error": result.get("error", ""),
                    })
                    if result.get("ok"):
                        job["completed"] += 1
                    else:
                        job["failed"] += 1

            with _batch_lock:
                _batch_jobs[batch_id]["status"] = "done"
                _batch_jobs[batch_id]["current"] = f"完成: {_batch_jobs[batch_id]['completed']} 成功, {_batch_jobs[batch_id]['failed']} 失败"

        except Exception as e:
            app.logger.error(f"[batch {batch_id}] Error: {e}")
            with _batch_lock:
                _batch_jobs[batch_id]["status"] = "error"
                _batch_jobs[batch_id]["current"] = str(e)

    t = threading.Thread(target=run_batch, daemon=True)
    t.start()

    return jsonify({"ok": True, "batch_id": batch_id, "msg": "started"})


@app.route("/batch/<batch_id>", methods=["GET"])
def batch_poll(batch_id):
    with _batch_lock:
        job = _batch_jobs.get(batch_id)
    if job is None:
        return jsonify({"ok": False, "error": "batch not found"}), 404
    return jsonify({
        "ok": True,
        "status": job["status"],
        "total": job["total"],
        "completed": job["completed"],
        "failed": job["failed"],
        "current": job["current"],
    })


@app.route("/backfill-tags", methods=["POST"])
def backfill_tags():
    """Backfill tags for existing documents that don't have tags yet."""
    data = request.get_json(silent=True) or {}
    api_key = data.get("api_key", "").strip()
    provider = data.get("provider", "deepseek").lower()
    if not api_key:
        api_key = load_llm_key(provider)
    if not api_key:
        return jsonify({"ok": False, "error": "missing api_key"}), 400

    model = "deepseek-chat" if provider == "deepseek" else "gpt-4o-mini"

    processed = 0
    skipped = 0
    errors = []

    for f in sorted(os.listdir(OUTPUT_DIR)):
        if not f.endswith(".md") or f.endswith("_texts.json"):
            continue
        doc_id = f[:-3]
        tags_path = os.path.join(OUTPUT_DIR, doc_id + "_tags.txt")
        if os.path.exists(tags_path):
            skipped += 1
            continue

        md_path = os.path.join(OUTPUT_DIR, f)
        with open(md_path, encoding="utf-8") as mf:
            md_content = mf.read()

        try:
            # Extract first 2000 chars as context, last 500 chars
            context = md_content[:2000]
            prompt = f"给这篇文章打 2 个标签：一个大类（如编程、金融、历史、科技、生活等），一个小类（具体准确的子类别）。用逗号分隔，只输出标签本身不要其他内容。\n\n文章开头：\n{context}"
            result = call_llm(provider, model, api_key, "", prompt)
            tags = [t.strip() for t in result.replace("、", ",").split(",") if t.strip()]
            with open(tags_path, "w", encoding="utf-8") as tgf:
                tgf.write(",".join(tags))
            os.chmod(tags_path, 0o644)
            processed += 1
        except Exception as e:
            errors.append(f"{doc_id}: {e}")

    return jsonify({
        "ok": True,
        "processed": processed,
        "skipped": skipped,
        "errors": errors,
    })


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=9001, threaded=True)
