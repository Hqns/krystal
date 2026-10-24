# Project state

This file is the single living summary of Krystal. It is updated at the end of every
working session. If it disagrees with any other document, this file wins and the
other document is stale.

Last updated: **2026-10-23**

## 1. Objective

Ship an Android app that posts the best-quality media WhatsApp Status will accept,
at a small fraction of the source file size, and provably better than PureStatus HD.

The user's framing: *"4K status without losing quality — even if the MB goes down, the
quality should remain like the original 4K or 2K."*

## 2. Product rules (do not violate)

1. **Never fight the encoder.** Park the file under WhatsApp's pass-through gate; do
   not try to out-compress a transcode that will happen anyway.
2. **Pass-through is the product.** If a file already passes, copy it byte-for-byte.
   A single decode can only make it worse.
3. **Never upscale.** A 720p source encoded at 4K spends bits on invented detail.
4. **Photos are never posted as photos.** The photo path caps the long edge near 1080
   (usually 960). A still clip carries 4K.
5. **Verify, do not assume.** Every output is re-probed; overshoot triggers an
   automatic re-encode at a lower target.
6. **The app prepares; the user posts.** No programmatic status posting.
7. **The user must not edit after encoding.** Any edit re-opens WhatsApp's transcoder.

## 3. Where we are

**Phase: core proven on Windows; the Android app encodes on-device.**

| Piece | State |
|---|---|
| Measurement of the delivery envelope | done, 2026-10-22 |
| Design spec rewritten to the measurements | done |
| Dart core (gate, planner, motion, encoder, verifier) | done, `dart analyze` clean |
| Desktop CLI end-to-end | done, 3 paths verified |
| Flutter Android scaffold | done, `com.hanspxl.myshine`; debug APK builds |
| `Ffmpeg` interface with desktop + FFmpegKit runners | done, 2026-10-23 |
| In-app picker, encode, progress, cancel, result | done, 2026-10-23 |
| Share-to-status handoff (FileProvider + `ACTION_SEND`) | done, 2026-10-23 |
| First on-device encode, confirmed end to end | done, 2026-10-23 |
| Foreground encode service | not started |
| Calibration UI | not started |

## 4. What was proven on 2026-10-22

- A **real 4K status** exists: 2160×3840 arrived bit-identical at 1,408 kbps.
- The gate is **bitrate-only**, between 1,785 and 1,836 kbps total.
- Resolution, duration and file size are not gated in the ranges tested
  (up to 4K, 30 s, 5.93 MB).
- Above the gate WhatsApp re-encodes to 720×1280 and the file drops to SSIM ~0.96
  against an ideal 720p reference; below it the file is bit-identical (0.9999).

Full evidence: [`MEASUREMENTS.md`](MEASUREMENTS.md).

## 5. What is next

1. ~~Flutter Android scaffold under `krystal/`~~ — done, `com.hanspxl.myshine`.
2. ~~`Ffmpeg` abstraction with an FFmpegKit runner~~ — done.
3. ~~FileProvider + share intent that hands the finished file to WhatsApp~~ — done.
4. First real encode on the Pixel 7a, confirmed by pulling the delivered file out of
   the Business `Sent` folder and matching MD5s.
5. Foreground service so a long encode survives the user leaving the app.
6. Calibration UI, then photo/EXIF/HEIC support.

Order and checkboxes: [`ROADMAP.md`](ROADMAP.md).

## 6. Open decisions

| Decision | State |
|---|---|
| Application id | `com.hanspxl.myshine`, chosen by the owner. Cheap to change now, expensive later. |
| Release signing key | owner's password; debug signing is enough until then |
| Git remote | optional; local history is already meaningful |
| UI language | English default; Swahili localisation later |

## 7. Repository map

```
D:\MAJANGA
├─ README.md                  entry point
├─ AGENTS.md                  operating specification for the agent
├─ docs/
│  ├─ PROJECT.md              this file
│  ├─ MEASUREMENTS.md         device evidence
│  ├─ ARCHITECTURE.md         code structure
│  ├─ BUILD.md                toolchain and commands
│  ├─ ROADMAP.md              phases
│  ├─ DECISIONS.md            decision log
│  ├─ 00-README.md            research index
│  ├─ 01..03-*.md             earlier research
│  └─ superpowers/specs/      the design spec
├─ krystal/                   Flutter app + Dart core + CLI
│  ├─ lib/src/                gate, planner, motion, encoder, verifier
│  ├─ lib/mobile/             FFmpegKit runner, job controller
│  ├─ lib/main.dart           app shell
│  └─ bin/krystal.dart        CLI
├─ assets/                    samples and outputs (media ignored by git)
├─ refs/                      reference material (large binaries ignored)
└─ research/                  scraping and review notes (node_modules ignored)
```

## 8. Working agreement

- Every completed unit ends in a git commit with a conventional message.
- `dart analyze` must be clean before a commit that touches `krystal/`.
- This file and `ROADMAP.md` are updated when a phase changes.
- Measurements go into `MEASUREMENTS.md` before they are used to justify a setting.
- Anything not measured is labelled as a default, not as a fact.

## 9. Session log

| Date | What happened |
|---|---|
| 2026-10-21 | Design approved; first spec written. |
| 2026-10-22 | Gate measured; 4K proven; spec rewritten; core rebuilt; repo initialised; Android scaffold added; application id moved to `com.hanspxl.myshine`; installed on the Pixel 7a; motion ladder validated on real footage; display-matrix rotation fixed. |
| 2026-10-23 | App made functional: `Ffmpeg` interface, FFmpegKit runner, picker, job controller with progress and cancel, FileProvider share. Prepared status files re-pushed to `Movies/Krystal` and `Download/krystal`, indexed by MediaStore. GitHub remote `Hqns/krystal` connected. First on-device encode: 66 s clip → two compliant 720×1280 parts; photo → 886×1918 still clip. Three posted statuses came back with identical video and audio MD5s. |
