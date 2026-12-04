import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

APP_ORIGIN = os.getenv("APP_ORIGIN", "https://sajjanthesoul.github.io").rstrip("/")
MAX_CLIP_SECONDS = 90
MAX_SOURCE_BYTES = 200 * 1024 * 1024
MAX_SOURCE_SECONDS = 30 * 60
JOB_TTL_SECONDS = 15 * 60
RATE_WINDOW_SECONDS = 60 * 60
RATE_LIMIT = 3
ROOT = Path(tempfile.gettempdir()) / "toolora-video-jobs"
ROOT.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Toolora Video API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[APP_ORIGIN],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)

jobs = {}
requests_by_ip = {}
lock = threading.Lock()
worker_busy = False


class TrimRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2048)
    start: float = Field(ge=0)
    end: float = Field(gt=0, le=MAX_SOURCE_SECONDS)
    authorized: bool = False


def validate_youtube_url(raw: str) -> str:
    try:
        parsed = urlparse(raw.strip())
    except Exception:
        raise ValueError("Enter a valid YouTube video URL.")
    host = (parsed.hostname or "").lower().rstrip(".")
    allowed = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be", "www.youtu.be"}
    if parsed.scheme != "https" or host not in allowed:
        raise ValueError("Only standard HTTPS YouTube video links are accepted.")
    if host.endswith("youtu.be"):
        video_id = parsed.path.strip("/").split("/")[0]
    else:
        video_id = parsed.query and dict(
            item.split("=", 1) if "=" in item else (item, "")
            for item in parsed.query.split("&")
        ).get("v", "")
        if not video_id and parsed.path.startswith("/shorts/"):
            video_id = parsed.path.split("/")[2] if len(parsed.path.split("/")) > 2 else ""
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id or ""):
        raise ValueError("That URL does not contain a valid YouTube video ID.")
    return raw.strip()


def client_ip(request: Request) -> str:
    # Trust only the platform's direct peer address; do not trust arbitrary forwarded headers.
    return request.client.host if request.client else "unknown"


def enforce_rate_limit(ip: str):
    now = time.time()
    with lock:
        recent = [t for t in requests_by_ip.get(ip, []) if now - t < RATE_WINDOW_SECONDS]
        if len(recent) >= RATE_LIMIT:
            raise HTTPException(429, "Free prototype limit reached: try again later.")
        recent.append(now)
        requests_by_ip[ip] = recent


def run_job(job_id: str, url: str, start: float, end: float):
    global worker_busy
    workdir = ROOT / job_id
    workdir.mkdir(parents=True, exist_ok=True)
    try:
        with lock:
            jobs[job_id]["status"] = "downloading"
            jobs[job_id]["message"] = "Getting the permitted source video…"

        template = str(workdir / "source.%(ext)s")
        command = [
            "python", "-m", "yt_dlp",
            "--no-playlist", "--no-warnings", "--no-progress",
            "--max-filesize", str(MAX_SOURCE_BYTES),
            "--match-filter", f"duration <= {MAX_SOURCE_SECONDS}",
            "--format", "best[height<=480][ext=mp4]/best[height<=480]/best[ext=mp4]/best",
            "--merge-output-format", "mp4",
            "--js-runtimes", "deno",
            "--remote-components", "ejs:github",
            "--output", template,
            url,
        ]
        result = subprocess.run(command, cwd=workdir, capture_output=True, text=True, timeout=240)
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "Source download failed.")[-1200:]
            raise RuntimeError(detail)

        candidates = [p for p in workdir.glob("source.*") if p.is_file() and p.suffix.lower() not in {".part", ".ytdl"}]
        if not candidates:
            raise RuntimeError("The source video was not available for processing.")
        source = max(candidates, key=lambda p: p.stat().st_size)
        if source.stat().st_size > MAX_SOURCE_BYTES:
            raise RuntimeError("The source exceeds the free prototype's 200 MB limit.")

        output = workdir / "toolora-clip.mp4"
        duration = end - start
        with lock:
            jobs[job_id]["status"] = "encoding"
            jobs[job_id]["message"] = "Creating your MP4 clip…"

        encode = [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-ss", str(start), "-i", str(source), "-t", str(duration),
            "-map", "0:v:0?", "-map", "0:a:0?",
            "-vf", "scale='min(854,iw)':-2",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "27",
            "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart",
            str(output),
        ]
        encoded = subprocess.run(encode, capture_output=True, text=True, timeout=240)
        if encoded.returncode != 0 or not output.exists() or output.stat().st_size == 0:
            raise RuntimeError((encoded.stderr or "MP4 encoding failed.")[-1200:])

        with lock:
            jobs[job_id].update(
                status="ready",
                message="Your MP4 clip is ready.",
                output=str(output),
                expires=time.time() + JOB_TTL_SECONDS,
            )
    except subprocess.TimeoutExpired:
        with lock:
            jobs[job_id].update(status="error", message="Processing timed out. Try a shorter or smaller source.")
    except Exception as exc:
        with lock:
            jobs[job_id].update(status="error", message=str(exc)[:1400])
    finally:
        # Remove source media as soon as the finished clip is available.
        for p in workdir.glob("source.*"):
            try:
                p.unlink()
            except OSError:
                pass
        with lock:
            worker_busy = False
        threading.Thread(target=cleanup_job, args=(job_id,), daemon=True).start()


def cleanup_job(job_id: str):
    time.sleep(JOB_TTL_SECONDS)
    with lock:
        jobs.pop(job_id, None)
    shutil.rmtree(ROOT / job_id, ignore_errors=True)


@app.get("/")
def home():
    return {"service": "Toolora Video API", "status": "online"}


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/api/trim")
def create_trim(payload: TrimRequest, request: Request):
    global worker_busy
    if not payload.authorized:
        raise HTTPException(400, "Confirm that you own this video or have permission to download and edit it.")
    if payload.end <= payload.start or payload.end - payload.start > MAX_CLIP_SECONDS:
        raise HTTPException(400, f"Choose a clip between 0.05 and {MAX_CLIP_SECONDS} seconds.")
    try:
        url = validate_youtube_url(payload.url)
    except ValueError as exc:
        raise HTTPException(400, str(exc))

    ip = client_ip(request)
    enforce_rate_limit(ip)
    with lock:
        if worker_busy:
            raise HTTPException(503, "The free video processor is busy. Please try again shortly.")
        worker_busy = True
        job_id = uuid.uuid4().hex
        jobs[job_id] = {
            "status": "queued",
            "message": "Your clip is queued.",
            "created": time.time(),
            "owner_ip": ip,
        }
    threading.Thread(target=run_job, args=(job_id, url, payload.start, payload.end), daemon=True).start()
    return {"jobId": job_id, "status": "queued"}


@app.get("/api/status/{job_id}")
def job_status(job_id: str, request: Request):
    with lock:
        job = jobs.get(job_id)
        if not job or job.get("owner_ip") != client_ip(request):
            raise HTTPException(404, "Job not found or expired.")
        return {"status": job["status"], "message": job["message"]}


@app.get("/api/download/{job_id}")
def download(job_id: str, request: Request):
    with lock:
        job = jobs.get(job_id)
        if not job or job.get("owner_ip") != client_ip(request):
            raise HTTPException(404, "Job not found or expired.")
        if job["status"] != "ready":
            raise HTTPException(409, "Your clip is not ready yet.")
        output = Path(job["output"])
    if not output.is_file():
        raise HTTPException(404, "The temporary clip has expired.")
    return FileResponse(output, media_type="video/mp4", filename="toolora-trimmed.mp4")
