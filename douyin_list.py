"""抖音博主视频列表提取工具
用法: python douyin_list.py <作者主页URL> [数量]
示例: python douyin_list.py "https://www.douyin.com/user/MS4w...xxx" 10
"""
import json, sys, time, re, os
import requests

COOKIE_FILE = "/data/douyin_cookies.txt"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Referer": "https://www.douyin.com/",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9",
}


def load_cookies():
    """从 Netscape 格式的 cookie 文件加载 cookie dict"""
    cookies = {}
    with open(COOKIE_FILE) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) >= 7:
                key, val = parts[5], parts[6]
                cookies[key] = val
    return cookies


def extract_sec_user_id(url):
    """从 URL 中提取 sec_user_id"""
    m = re.search(r"/user/([A-Za-z0-9_-]+)", url)
    if m:
        return m.group(1)
    raise ValueError("URL 格式不对，找不到 sec_user_id")


def list_videos_from_html(sec_user_id, cookies, count=20):
    """从用户页面 HTML 中提取视频列表"""
    url = f"https://www.douyin.com/user/{sec_user_id}"
    resp = requests.get(url, headers=HEADERS, cookies=cookies, timeout=15)
    if resp.status_code != 200:
        print(f"页面返回 {resp.status_code}")
        return []

    html = resp.text
    videos = []

    # 方法1: 从 window.__INITIAL_STATE__ 中提取
    m = re.search(r"window\.__INITIAL_STATE__\s*=\s*({.*?});\s*</script>", html, re.DOTALL)
    if m:
        try:
            state = json.loads(m.group(1))
            aweme_list = (state.get("user", {}).get("awemeList", []) or
                          state.get("userPage", {}).get("awemeList", []))
            for item in aweme_list:
                if len(videos) >= count:
                    break
                video_id = item.get("aweme_id", "") or item.get("id", "")
                title = item.get("desc", "") or ""
                title = title.split("#")[0].strip()[:40] if title else ""
                if video_id:
                    videos.append({"url": f"https://www.douyin.com/video/{video_id}", "title": title})
            if videos:
                return videos
        except (json.JSONDecodeError, KeyError, TypeError):
            pass

    # 方法2: 从 SSR 数据中提取
    m = re.search(r"window\._SSR_HYDRATED_DATA\s*=\s*({.*?});?\s*</script>", html, re.DOTALL)
    if m:
        try:
            state = json.loads(m.group(1))
            items = (state.get("userPage", {}).get("awemeList", []) or
                     state.get("aweme", {}).get("list", []))
            for item in items:
                if len(videos) >= count:
                    break
                video_id = item.get("aweme_id", "")
                title = item.get("desc", "").split("#")[0].strip()[:40] if item.get("desc") else ""
                if video_id:
                    videos.append({"url": f"https://www.douyin.com/video/{video_id}", "title": title})
            if videos:
                return videos
        except (json.JSONDecodeError, KeyError, TypeError):
            pass

    # 方法3: 正则匹配 video/xxxxx 链接
    ids = re.findall(r'href="https?://www\.douyin\.com/video/(\d+)"', html)
    seen = set()
    for vid in ids:
        if len(videos) >= count:
            break
        if vid not in seen:
            seen.add(vid)
            videos.append({"url": f"https://www.douyin.com/video/{vid}", "title": ""})

    return videos


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: python douyin_list.py <作者主页URL> [数量]")
        sys.exit(1)

    url = sys.argv[1]
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 20

    try:
        sec_user_id = extract_sec_user_id(url)
        print(f"用户 ID: {sec_user_id}")
        print(f"正在获取视频列表（最多 {count} 个）...")

        cookies = load_cookies()
        print(f"已加载 {len(cookies)} 个 cookie")

        videos = list_videos_from_html(sec_user_id, cookies, count)

        if not videos:
            print("\nNo videos found. Possible reasons:")
            print("  - Cookie expired (re-export from browser)")
            print("  - User has no public videos")
            print("  - Douyin anti-scraping updated")
            sys.exit(1)

        print(f"\nGot {len(videos)} videos:\n")
        for i, v in enumerate(videos, 1):
            print(f"{i:2d}. {v['url']}")
            if v['title']:
                print(f"    {v['title'][:40]}")

        # Save to JSON
        json_path = "/tmp/douyin_videos.json"
        with open(json_path, "w") as f:
            json.dump(videos, f, ensure_ascii=False)
        print(f"\nList saved to {json_path}")

    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)
