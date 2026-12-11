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


## AI Video Studio setup

The API also supports text-to-video and image-to-video through fal.ai's Wan 2.7 endpoints.

1. Create a fal.ai account and an API key from the fal dashboard.
2. In the Render dashboard, open the `toolora-video-api` service and add `FAL_KEY` as a secret environment variable. Never put this key in frontend code or GitHub.
3. Deploy the latest repository changes. The Render service uses the existing `APP_ORIGIN` CORS setting.
4. Copy the deployed service's public HTTPS URL. In Toolora, open AI Video Studio → Backend connection settings, paste that URL, and save it.
5. Submit text prompts or upload an image to generate a short video.

The generation endpoints are `POST /api/generate` and `GET /api/generate/status/{request_id}`. The API keeps provider credentials server-side. Requests are limited by the existing prototype per-IP rate limiter. Video generation is not free: fal.ai charges according to its current model pricing, and generated video URLs are temporary. Check pricing and usage limits in your fal dashboard before enabling this feature for public users.
