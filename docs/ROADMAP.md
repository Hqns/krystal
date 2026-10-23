# Roadmap

Legend: `[x]` done · `[~]` in progress · `[ ]` not started

## Phase 0 — Measurement

- [x] Build the two-account rig on one phone
- [x] Prove pass-through by elementary-stream MD5
- [x] Sweep bitrate from 534 to 1,934 kbps
- [x] Locate the gate (1,785 pass / 1,836 fail)
- [x] Prove 4K geometry passes (2160×3840 at 1,408 kbps)
- [x] Prove duration and size are not gated (30 s / 5.93 MB)
- [x] Measure the photo path ceiling (540×960 / 607×1080)
- [x] Measure the above-gate transcode (720×1280, SSIM 0.96)

## Phase 1 — Core engine (Windows)

- [x] `Gate`, `MotionClass`, `StatusProfile` model
- [x] Pass-through planner with byte-identical hand-over
- [x] Motion classifier (`tblend` + `signalstats`)
- [x] Content-based resolution ladder, no upscaling
- [x] Two-pass ABR at 1,720 kbps total
- [x] Retry-on-overshoot (×0.94, ×0.88)
- [x] Still clips at native resolution with silent AAC
- [x] Full→limited range fix for JPEG sources
- [x] `dart analyze` clean, CLI green
- [x] Motion thresholds validated on real footage (2026-10-22)

## Phase 2 — Android shell

- [x] `flutter create` Android platform under `krystal/`
- [x] Application id `com.damtechdesigns.krystal`
- [x] `minSdk 24`, `compileSdk 36`, `targetSdk 36`, Java 17
- [x] First debug APK builds (312 MB, all ABIs; release will split per ABI)
- [x] Installed on the Pixel 7a as `com.hanspxl.myshine`
- [~] FFmpegKit dependency and `Ffmpeg` abstraction backed by it
- [ ] File picker, multi-select
- [ ] Queue screen with per-item state
- [ ] Progress screen with cancel

## Phase 3 — Foreground service and first device encode

- [ ] Foreground service with notification and progress
- [ ] Run one encode on the Pixel 7a
- [ ] Pull the output and verify it against the gate
- [ ] Post it and confirm bit-identical delivery

## Phase 4 — Share to WhatsApp

- [ ] FileProvider configuration
- [ ] `ACTION_SEND` hand-off with `video/mp4`
- [ ] "Do not edit" guidance in the share sheet
- [ ] End-to-end: pick → encode → share → status arrives untouched

## Phase 5 — Photos

- [ ] Still clip path wired into the app
- [ ] EXIF orientation
- [ ] HEIC input via platform decoder
- [ ] HDR photo tone mapping

## Phase 6 — Calibration UI

- [ ] Chart generation on device
- [ ] Post-and-return loop with both retrieval paths
- [ ] Device profile written to app storage
- [ ] Motion-threshold refinement from the user's own clips

## Phase 7 — Polish

- [ ] HDR video tone mapping with `zscale`
- [ ] Scene-aware splitting above 60 s
- [ ] Localisation (English, Swahili)
- [ ] Battery and thermal guardrails

## Phase 8 — Release

- [ ] Release keystore
- [ ] Signed AAB/APK, `--split-per-abi`
- [ ] Trim FFmpegKit to the codecs Krystal actually uses (APK size)
- [ ] Store listing, screenshots, privacy policy
- [ ] Comparison shots against PureStatus HD

## Definition of done for v1

A user picks a 4K clip, Krystal produces a file at or below 1,750 kbps, hands it to
WhatsApp, and the status that appears is **bit-identical** to that file — verified by
pulling it back out of `Sent/` and matching MD5s.
