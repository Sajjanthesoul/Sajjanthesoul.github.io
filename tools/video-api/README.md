# Toolora Video API

A small, temporary-processing API for Toolora's video trimmer. It accepts YouTube URLs only when the visitor confirms they own the video or have permission to download and edit it.

## Deploy on Render Free

1. Create a Render account and connect the GitHub repository `Sajjanthesoul/Sajjanthesoul.github.io`.
2. Choose **New → Blueprint** and select this repository. Render reads the root `render.yaml`.
3. Keep the service on the **Free** plan. Do not add a paid instance or persistent disk.
4. After deployment, copy the service URL (for example, `https://toolora-video-api.onrender.com`).
5. Configure Toolora's video-trimmer frontend to use that API URL.

## API

- `GET /` and `GET /health`: health checks.
- `POST /api/trim`: JSON body: `{"url":"https://www.youtube.com/watch?v=...","start":0,"end":30,"authorized":true}`.
- `GET /api/status/{jobId}`: poll job state.
- `GET /api/download/{jobId}`: download completed MP4.

The API restricts URLs to YouTube hosts, allows one active encode, limits clips to 90 seconds, source files to 200 MB and source duration to 30 minutes, applies a small per-IP rate limit, and deletes temporary output after 15 minutes. Jobs are held in memory and disappear on service restart.

## Important free-tier limitations

Render Free services sleep after 15 minutes of inactivity, may restart, have limited memory/CPU, and use an ephemeral filesystem. First requests can be slow, and processing may fail for large or complex videos. This is a prototype, not a guaranteed production video service.

Use only videos you own or are authorized to download and edit, and comply with YouTube's terms and applicable copyright law. This service does not bypass DRM or private-video access controls.
