# -*- coding: utf-8 -*-
"""Mobile-first downloader: Instagram, Facebook, TikTok, YouTube."""
import os, re, json, time, shutil, tempfile, mimetypes, subprocess
import requests
from flask import Flask, request, jsonify, send_file, abort

import yt_dlp

APP_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(APP_DIR, "static")
TMP_ROOT = os.path.join(tempfile.gettempdir(), "dlapp")
os.makedirs(TMP_ROOT, exist_ok=True)

UA = ("Mozilla/5.0 (Linux; Android 13; SM-A165F) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36")

app = Flask(__name__, static_folder=STATIC, static_url_path="")

PLATFORMS = [
    ("youtube", ("youtube.com", "youtu.be", "youtube-nocookie.com")),
    ("instagram", ("instagram.com", "instagr.am", "ig.me")),
    ("tiktok", ("tiktok.com", "vt.tiktok.com", "vm.tiktok.com")),
    ("facebook", ("facebook.com", "fb.watch", "fb.com", "fb.me")),
]
LABELS = {"youtube": "يوتيوب", "instagram": "إنستجرام", "tiktok": "تيك توك",
          "facebook": "فيسبوك", "other": "موقع تاني"}


class UserError(Exception):
    def __init__(self, ar, code="error"):
        self.ar = ar
        self.code = code


def detect(url):
    host = re.sub(r"^https?://", "", url, flags=re.I).split("/")[0].lower()
    host = host.split(":")[0]
    for name, doms in PLATFORMS:
        for d in doms:
            if host == d or host.endswith("." + d):
                return name
    return "other"


def clean_url(raw):
    url = (raw or "").strip()
    if not url:
        raise UserError("اللينك فاضي.", "bad_url")
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    host = re.sub(r"^https?://", "", url, flags=re.I).split("/")[0].lower()
    if re.match(r"^\d+\.\d+\.\d+\.\d+$", host) or host in ("localhost",) or host.endswith(".local"):
        raise UserError("اللينك مش مقبول.", "bad_url")
    if detect(url) == "other":
        raise UserError("الموقع ده مش مدعوم. اللينك لازم يكون من يوتيوب أو إنستجرام أو تيك توك أو فيسبوك.", "unsupported")
    return url


def _opts(extra=None):
    o = {
        "quiet": True, "no_warnings": True, "noplaylist": True,
        "nocheckcertificate": True, "cachedir": False,
        "socket_timeout": 30, "retries": 2, "fragment_retries": 3,
        "user_agent": UA,
        "http_headers": {"Accept-Language": "en-US,en;q=0.9"},
        "restrictfilenames": True, "windowsfilenames": True,
        "concurrent_fragment_downloads": 4,
        "extractor_args": {"youtube": {"player_client": ["default", "web"]}},
    }
    if extra:
        o.update(extra)
    return o


def map_error(exc):
    m = str(exc)
    low = m.lower()
    if "sign in to confirm" in low or "not a bot" in low:
        return UserError("يوتيوب رافض التحميل من السيرفر ده دلوقتي (بيتحقق إن مش روبوت). "
                         "اللينكات التانية من إنستجرام وتيك توك وفيسبوك شغالة.", "youtube_blocked")
    if "only available for registered users" in low or "use --cookies" in low or "login required" in low:
        return UserError("الفيديو ده محتاج تسجيل دخول. جرّب لينك فيديو عام (Public).", "login_required")
    if "private" in low:
        return UserError("الفيديو خاص (Private) ومش متاح للتحميل.", "private")
    if "unsupported url" in low:
        return UserError("اللينك ده مش فيديو مدعوم.", "unsupported")
    if "unavailable" in low or "not available" in low or "removed" in low or "404" in low:
        return UserError("الفيديو مش موجود أو اتشال، أو اللينك غلط.", "unavailable")
    if "unable to obtain file audio codec" in low or "no audio" in low:
        return UserError("الفيديو ده مفيش فيه صوت أصلاً.", "no_audio")
    if "timed out" in low or "timeout" in low:
        return UserError("السيرفر اتأخر في الرد. جرّب تاني.", "timeout")
    short = m.strip().splitlines()[0][:160]
    return UserError("مقدرتش أحمّل اللينك ده. (" + short + ")", "failed")


_INFO_CACHE = {}


def ytdlp_info(url):
    hit = _INFO_CACHE.get(url)
    now = time.time()
    if hit and now - hit[0] < 300:
        return hit[1]
    try:
        with yt_dlp.YoutubeDL(_opts({"skip_download": True})) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as exc:
        raise map_error(exc)
    if info.get("entries"):
        info = info["entries"][0]
    _INFO_CACHE[url] = (now, info)
    return info


# ---------- TikTok fallback (tikwm public API) ----------

def tikwm(url):
    try:
        r = requests.get("https://www.tikwm.com/api/", params={"url": url, "hd": 1},
                         headers={"User-Agent": UA}, timeout=25)
        data = r.json()
    except Exception:
        return None
    if data.get("code") != 0 or not data.get("data"):
        return None
    return data["data"]


def _abs(url):
    if not url:
        return None
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("/"):
        return "https://www.tikwm.com" + url
    return url


# ---------- metadata for the UI ----------

def build_info(raw_url):
    url = clean_url(raw_url)
    platform = detect(url)
    out = {"url": url, "platform": platform, "platform_label": LABELS.get(platform, ""),
           "title": "", "thumbnail": "", "duration": 0, "width": 0, "height": 0,
           "modes": ["video", "audio", "image"], "note": ""}
    if platform == "tiktok":
        tw = None
        try:
            info = ytdlp_info(url)
            out["title"] = info.get("title") or ""
            out["thumbnail"] = info.get("thumbnail") or ""
            out["duration"] = int(info.get("duration") or 0)
            out["height"] = int(info.get("height") or 0)
            return out
        except UserError:
            tw = tikwm(url)
            if not tw:
                raise
        out["title"] = (tw.get("title") or "").strip() or "فيديو تيك توك"
        out["thumbnail"] = _abs(tw.get("origin_cover") or tw.get("cover") or "")
        out["duration"] = int(tw.get("duration") or 0)
        return out
    info = ytdlp_info(url)
    out["title"] = (info.get("title") or "").strip() or "فيديو"
    out["thumbnail"] = info.get("thumbnail") or ""
    out["duration"] = int(info.get("duration") or 0)
    out["height"] = int(info.get("height") or 0)
    return out


# ---------- downloading ----------

def safe_name(title, ext):
    t = re.sub(r"[\\/:*?\"<>|\r\n\t]+", " ", title or "").strip()
    t = re.sub(r"\s+", " ", t)[:70].strip() or "download"
    return t + "." + ext


def _find(outdir, exts):
    for f in os.listdir(outdir):
        if os.path.splitext(f)[1].lower() in exts:
            return os.path.join(outdir, f)
    files = [os.path.join(outdir, f) for f in os.listdir(outdir)]
    return files[0] if files else None


def grab_video(url, platform):
    outdir = tempfile.mkdtemp(dir=TMP_ROOT)
    opts = _opts({
        "format": "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b",
        "merge_output_format": "mp4",
        "outtmpl": os.path.join(outdir, "v.%(ext)s"),
    })
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
    except Exception as exc:
        if platform == "tiktok":
            tw = tikwm(url)
            if tw:
                link = _abs(tw.get("hdplay") or tw.get("play"))
                if link:
                    path = _fetch(link, outdir, "mp4")
                    return path, safe_name(tw.get("title") or "tiktok", "mp4"), "video/mp4"
        shutil.rmtree(outdir, ignore_errors=True)
        raise map_error(exc)
    if info.get("entries"):
        info = info["entries"][0]
    path = _find(outdir, (".mp4", ".mkv", ".webm", ".mov"))
    if not path:
        shutil.rmtree(outdir, ignore_errors=True)
        raise UserError("التحميل خلص بس الملف مش موجود. جرّب تاني.", "failed")
    ext = os.path.splitext(path)[1].lstrip(".").lower()
    mime = "video/mp4" if ext == "mp4" else "video/" + ext
    return path, safe_name(info.get("title") or "video", ext), mime


def grab_audio(url, platform):
    outdir = tempfile.mkdtemp(dir=TMP_ROOT)
    try:
        probe = ytdlp_info(url)
        fmts = probe.get("formats") or []
        if fmts and all(f.get("acodec") == "none" for f in fmts):
            shutil.rmtree(outdir, ignore_errors=True)
            raise UserError("الفيديو ده مفيش فيه صوت.", "no_audio")
    except UserError as e:
        if e.code == "no_audio":
            raise
    except Exception:
        pass
    opts = _opts({
        "format": "ba/b",
        "outtmpl": os.path.join(outdir, "a.%(ext)s"),
        "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3",
                            "preferredquality": "192"}],
    })
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
    except Exception as exc:
        if platform == "tiktok":
            tw = tikwm(url)
            if tw:
                link = _abs(tw.get("music"))
                if link:
                    path = _fetch(link, outdir, "mp3")
                    return path, safe_name(tw.get("title") or "tiktok", "mp3"), "audio/mpeg"
        shutil.rmtree(outdir, ignore_errors=True)
        raise map_error(exc)
    if info.get("entries"):
        info = info["entries"][0]
    path = _find(outdir, (".mp3", ".m4a", ".opus", ".aac", ".wav"))
    if not path:
        shutil.rmtree(outdir, ignore_errors=True)
        raise UserError("مقدرتش أطلع الصوت من اللينك ده.", "failed")
    ext = os.path.splitext(path)[1].lstrip(".").lower()
    mime = "audio/mpeg" if ext == "mp3" else "audio/" + ext
    return path, safe_name(info.get("title") or "audio", ext), mime


def grab_image(url, platform):
    outdir = tempfile.mkdtemp(dir=TMP_ROOT)
    best = None
    title = "image"
    if platform == "tiktok":
        tw = tikwm(url)
        if tw:
            best = _abs(tw.get("origin_cover") or tw.get("cover"))
            title = tw.get("title") or "tiktok"
    if not best:
        try:
            info = ytdlp_info(url)
        except UserError:
            shutil.rmtree(outdir, ignore_errors=True)
            raise
        title = info.get("title") or "image"
        cands = []
        for f in info.get("formats") or []:
            if (f.get("vcodec") in (None, "none")) and (f.get("acodec") in (None, "none")) and f.get("url"):
                cands.append((f.get("width") or 0, f.get("height") or 0, f["url"]))
        for t in info.get("thumbnails") or []:
            if t.get("url"):
                cands.append((t.get("width") or 0, t.get("height") or 0, t["url"]))
        if info.get("thumbnail"):
            cands.append((0, 0, info["thumbnail"]))
        if not cands:
            shutil.rmtree(outdir, ignore_errors=True)
            raise UserError("مفيش صورة متاحة للفيديو ده.", "no_image")
        cands.sort(key=lambda c: c[0] * c[1], reverse=True)
        best = cands[0][2]
    path = _fetch(best, outdir, "jpg")
    w, h = _probe_dims(path)
    if w * h < 300000:
        try:
            vpath, _vn, _vm = grab_video(url, platform)
            frame = _frame(vpath, outdir)
            if frame:
                fw, fh = _probe_dims(frame)
                if fw * fh > w * h:
                    path = frame
        except Exception:
            pass
    ext = os.path.splitext(path)[1].lstrip(".").lower() or "jpg"
    mime = MIME_IMG.get(ext, "image/jpeg")
    return path, safe_name(title, ext), mime


MIME_IMG = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png",
            "webp": "image/webp", "gif": "image/gif"}


def _probe_dims(path):
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                              "-show_entries", "stream=width,height", "-of", "csv=p=0", path],
                             capture_output=True, text=True, timeout=25).stdout.strip()
        w, h = out.split(",")[:2]
        return int(w), int(h)
    except Exception:
        return 0, 0


def _frame(video_path, outdir):
    dst = os.path.join(outdir, "frame.jpg")
    try:
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "0.6", "-i", video_path,
                        "-frames:v", "1", "-q:v", "2", dst], capture_output=True, timeout=90)
        if os.path.exists(dst) and os.path.getsize(dst) > 2000:
            return dst
    except Exception:
        pass
    return None


def _fetch(link, outdir, ext):
    r = requests.get(link, headers={"User-Agent": UA, "Referer": "https://www.tiktok.com/"},
                     timeout=90, stream=True)
    r.raise_for_status()
    ctype = (r.headers.get("Content-Type") or "").lower()
    if "webp" in ctype:
        ext = "webp"
    elif "png" in ctype:
        ext = "png"
    path = os.path.join(outdir, "media." + ext)
    with open(path, "wb") as fh:
        for chunk in r.iter_content(262144):
            if chunk:
                fh.write(chunk)
    return path


# ---------- routes ----------

@app.get("/")
def index():
    return send_file(os.path.join(STATIC, "index.html"))


@app.get("/api/health")
def health():
    return jsonify({"ok": True, "yt_dlp": yt_dlp.version.__version__})


@app.post("/api/info")
def api_info():
    data = request.get_json(silent=True) or {}
    try:
        return jsonify({"ok": True, "info": build_info(data.get("url"))})
    except UserError as e:
        return jsonify({"ok": False, "code": e.code, "message": e.ar}), 400


@app.get("/api/download")
def api_download():
    mode = request.args.get("mode", "video")
    if mode not in ("video", "audio", "image"):
        abort(400)
    try:
        url = clean_url(request.args.get("url"))
        platform = detect(url)
        fn = {"video": grab_video, "audio": grab_audio, "image": grab_image}[mode]
        path, name, mime = fn(url, platform)
    except UserError as e:
        return jsonify({"ok": False, "code": e.code, "message": e.ar}), 400
    except Exception as e:
        return jsonify({"ok": False, "code": "failed", "message": map_error(e).ar}), 400
    resp = send_file(path, mimetype=mime, as_attachment=True, download_name=name,
                     max_age=0)
    outdir = os.path.dirname(path)

    @resp.call_on_close
    def _cleanup():
        shutil.rmtree(outdir, ignore_errors=True)
    return resp


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 7860)), threaded=True)
