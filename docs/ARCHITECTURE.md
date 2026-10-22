# Architecture

## 1. Shape

```
             ┌──────────────────────────────────────────────┐
             │                Android app                   │
             │  picker → queue → progress → share sheet     │
             └───────────────────────┬──────────────────────┘
                                     │
             ┌───────────────────────▼──────────────────────┐
             │           core (pure Dart, no Flutter)       │
             │  Probe → Planner → Encoder → Verify          │
             └───────────────────────┬──────────────────────┘
                                     │
                          ffmpeg / ffprobe process
```

The core knows nothing about Flutter or Android. It takes a path, returns a plan or a
finished file, and runs identically on Windows and on the phone. That is what makes
the desktop loop possible.

## 2. Modules

| File | Responsibility |
|---|---|
| `lib/src/models.dart` | `MediaInfo`, `Gate`, `MotionClass`, `StatusProfile`, `SegmentPlan`, `EncodePlan`, `EncodeResult` |
| `lib/src/probe.dart` | ffprobe → `MediaInfo`, including rotation, HDR, channel layout |
| `lib/src/plan.dart` | Pure decision: pass-through or encode, target geometry, bitrate |
| `lib/src/motion.dart` | Motion score via `tblend=difference,signalstats` on a 256×256 downscale |
| `lib/src/filters.dart` | Builds the `-filter_complex` graph, HDR tone map, full→limited range |
| `lib/src/ffmpeg.dart` | Process wrapper, progress parsing, scene cuts, capability probes |
| `lib/src/encode.dart` | Runs the plan, two-pass ABR, retry on overshoot, still clips |
| `lib/src/verify.dart` | SSIM against the ideal filtered reference, compliance verdict |
| `lib/src/calibrate.dart` | Calibration chart generation and device profile writing |
| `bin/krystal.dart` | CLI: `inspect`, `make`, `chart`, `check` |

## 3. Decision flow

```
                     ┌──────────────────┐
   input ──────────► │ probe MediaInfo  │
                     └────────┬─────────┘
                              ▼
              ┌───────────────────────────────┐
              │ under the gate, mp4, h264,    │──yes──► copy byte-for-byte
              │ yuv420p, aac, no trim needed? │
              └───────────────┬───────────────┘
                              │ no
                              ▼
                  ┌───────────────────────┐
                  │ motion score (video)  │
                  │ still (photo)         │
                  └───────────┬───────────┘
                              ▼
                  ┌───────────────────────┐
                  │ pick long edge:       │
                  │ still 3840            │
                  │ near-static 2560      │
                  │ light 1920            │
                  │ general 1280          │
                  │ heavy 960             │
                  └───────────┬───────────┘
                              ▼
                  ┌───────────────────────┐
                  │ two-pass ABR          │
                  │ 1,720 kbps total      │
                  └───────────┬───────────┘
                              ▼
                  ┌───────────────────────┐
                  │ re-probe; > 1,785 ?   │──yes──► retry ×0.94, ×0.88
                  └───────────┬───────────┘
                              ▼
                        verified output
```

## 4. Pass-through rules

A file is handed over untouched only when **all** of these hold:

- container is `.mp4`, `.m4v` or `.mov`
- video codec `h264`, pixel format `yuv420p` or `yuvj420p`
- audio is AAC (or absent)
- no trim, no split, no scene-cut segmenting required
- duration ≤ 60 s, size ≤ 16 MB
- measured total bitrate ≤ 1,750 kbps

The hand-over is `File.copy`. Not a remux. Byte-identical, provable with SHA-256.

## 5. Why geometry is not a fixed canvas

The earlier design forced every input onto a 1080×1920 canvas with blur bars. That
spends bits on pixels that are not the picture and changes how the status looks.

Krystal preserves the source aspect and fits inside a box whose long edge comes from
the motion class. Padding is a no-op when the aspect already matches, so landscape
stays landscape, portrait stays portrait, square stays square.

## 6. Android integration (planned)

| Concern | Plan |
|---|---|
| Encoding engine | `ffmpeg_kit_flutter_new` (FFmpegKit with x264, aarch64) |
| Long jobs | Foreground service with a progress notification |
| File hand-off | `FileProvider` + `ACTION_SEND` with `video/mp4` |
| Picker | `ACTION_OPEN_DOCUMENT` / photo picker, multiple selection |
| Storage | App-private working directory, then a shareable cache copy |
| Posting | The user posts. No programmatic status publishing. |

The core is written against an `Ffmpeg` abstraction so the Android build can swap the
process runner for FFmpegKit without touching planner or encoder logic.

## 7. Failure policy

- Encoder overshoot → automatic retry at 0.94×, then 0.88×, then a loud warning.
- Source unreadable → fail the item, keep the queue moving.
- HDR without `zscale` → tone map with `colorspace` and warn about the flattening.
- Storage full → stop before writing, report the shortfall.
- Any output above the gate is never silently presented as compliant.
