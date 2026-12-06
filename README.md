---
title: Video Downloader
emoji: ⬇️
colorFrom: green
colorTo: gray
sdk: docker
app_port: 7860
pinned: false
---

# Video Downloader (Arabic, phone-first)

Paste a public link from Instagram, Facebook, TikTok or YouTube and download it as
video (best quality), MP3 audio, or the highest-resolution image.

Engine: yt-dlp + ffmpeg. TikTok falls back to the tikwm public API when yt-dlp is
blocked. YouTube often refuses datacenter IPs with a bot check; that failure is
reported to the user in Arabic instead of failing silently.
