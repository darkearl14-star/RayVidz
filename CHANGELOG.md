# Changelog

## 2026-11-15 - General subtitle workflow

- Added local Whisper speech-to-subtitle transcription for project audio and video assets.
- Added sentence and length-based subtitle cue grouping, confidence indicators, editable timing, SRT import/export, and per-project saved drafts.
- Added API coverage for subtitle transcription responses, saved drafts, and overlap validation.

## 2026-11-15 - Paskong Okada lyric sync

- Added local Whisper word-timestamp analysis and confidence-gated cue alignment.
- Added a review-before-apply timing panel; uncertain matches keep the original cue times.
- Constrained PyAV below 19 for compatibility with faster-whisper 1.2.1 and added Python 3.13 setup fallback.
- Added API and sequence-alignment coverage for timing proposals and low-confidence fallback.

## 2026-11-15 — Paskong Okada lyric workflow

- Added a one-click project starter for the bundled song, artwork, and timed lyrics.
- Added local Ollama lyric formatting suggestions with review-before-apply and server-side checks that preserve each cue's word order and timing.
- Added API coverage for valid lyric formatting and rejection of changed words.

## 2026-11-15 — First implementation pass

- Created the local FastAPI, SQLite, React, TypeScript, and Vite application.
- Added project management, local media import, editable scenes, and Ollama storyboard drafting.
- Added persistent export jobs and FFmpeg assembly with optional NVENC, transitions, narration captions, and soundtrack audio.
- Added Windows setup/build/start scripts and the project continuity documents.
- Installed Python 3.12.10, Node.js 24.20.0, Git 2.56.0.4, and FFmpeg/FFprobe 9.0.2 per user authorization.
- Verified the TypeScript production build and Python syntax. API and export verification is next.
