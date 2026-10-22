# Krystal — design

A status encoder that measures WhatsApp instead of guessing at it.

## 1. Product thesis

Every competitor ships one hard-coded preset. But the thing being optimised against — WhatsApp's
transcoder — differs by app version, phone SoC, Android build and status history. A fixed preset is
wrong on most devices.

Krystal has two halves:

1. **A best-practice encoder** that produces a file WhatsApp is likely to accept untouched.
2. **A calibration loop** that posts a known chart, measures what came back, and rewrites the encoder
   settings for that phone.

Half 1 is table stakes. Half 2 is the moat, and it is honest: the app can *show* you the measured
resolution and bitrate of your own status.

## 2. The recipe

### 2.1 Video

Target geometry: 1080 × 1920 (9:16), 30 fps CFR, 8-bit 4:2:0, SDR BT.709, square pixels.

```
scale=1080:1920:force_original_aspect_ratio=decrease:flags=lanczos+accurate_rnd+full_chroma_int
unsharp=5:5:0.45:5:5:0.0
format=yuv420p
setsar=1
fps=30
```

Why each step:

- **Lanczos + accurate rounding + full chroma interpolation** — a proper resample costs nothing in
  file size and preserves detail that WhatsApp's own scaler would smear.
- **`unsharp` on luma only** — restores acutance lost to downscaling. 0.45 is deliberately mild;
  more produces halos that H.264 then amplifies into ringing.
- **`fps=30` CFR** — variable-frame-rate phone captures confuse the transcoder and stutter on
  playback.
- **`format=yuv420p`** — 10-bit or 4:2:2 output is the single most common cause of "video cannot be
  played" on Android.

Encoder:

```
-c:v libx264 -preset slower -crf 19
-maxrate <budget> -bufsize <2×budget>
-profile:v high -level 4.0
-g 60 -keyint_min 30 -sc_threshold 40
-x264-params aq-mode=3:aq-strength=1.0:psy-rd=1.0,0.15:deblock=-1,-1:ref=4:bframes=3
```

Capped CRF, not fixed bitrate: simple content stays small, complex content is held at the ceiling.
The ceiling is the number that matters — it is what WhatsApp's pass-through check reads.

Audio: AAC-LC, 48 kHz, stereo, 128 kbps, `-movflags +faststart`, `-map_metadata -1`.

### 2.2 The bitrate budget

```
budget = min(maxBitrate, (maxBytes × 8 / duration) − audioBitrate)
```

Defaults: `maxBitrate = 4.0 Mbps`, `maxBytes = 16 MiB`, `audioBitrate = 128 kbps`.

| Segment length | Budget | Fits 16 MiB? |
|---|---|---|
| 30 s | 4.0 Mbps | yes (15.0 MB) |
| 60 s | 2.1 Mbps | yes (15.8 MB) |
| 60 s with 32 MiB cap | 4.0 Mbps | yes (30 MB) |

The app exposes the trade-off as **"Sharpness vs length"** rather than hiding it behind a 30 s cut.

### 2.3 Fill mode

Sources that are not 9:16 get three choices:

- **Blur** (default): blurred, darkened, scaled-to-cover copy behind a scaled-to-fit foreground.
- **Pad**: black bars.
- **Crop**: cover + centre crop. Highest sharpness, loses edges.

### 2.4 Photos

Two modes, both clearly labelled:

**Photo (native)** — write a JPEG at the maximum edge WhatsApp will keep, quality 95, 4:4:4 source
downsampled to 4:2:0 with dithering. Stays a photo. Best for chats and for people who hate that the
status is technically a video.

**Still (max sharpness)** — loop the photo into a 4 s clip, no motion, `-tune stillimage -crf 16`.
Static content compresses almost perfectly, so this survives WhatsApp's video path with far more
detail than the JPEG path. Optional `--still-4k` renders at 2160 × 3840: if the device's calibration
shows that resolution survives, this is a literal 4K status.

### 2.5 Splitting

- Segment count `n = ceil(duration / maxSegment)`.
- Ideal boundaries at `duration × i / n`.
- Snap each boundary to the strongest scene cut within ±1.5 s, so cuts land on cuts.
- Never overlap. Never re-encode the same frame twice.

### 2.6 HDR

If the source is PQ or HLG (or 10-bit BT.2020):

```
zscale=t=linear:npl=100,format=gbrpf32le
zscale=p=bt709
tonemap=hable:desat=0
zscale=t=bt709:m=bt709:r=tv
format=yuv420p
```

If `zscale` is unavailable in the bundled FFmpeg, the app refuses to pretend: it warns, converts with
`colorspace` and marks the output as "HDR flattened".

## 3. Calibration

The feature nobody ships.

**Step 1 — chart.** `krystal calibrate chart` writes a 4-second clip containing:
- a 2160 × 3840 test pattern (fine grid, colour bars, moving element),
- the exact dimensions rendered into the frame,
- a 1 kHz tone.

**Step 2 — post it.** The user posts it to their status with the audience set to "Only share with…"
(a single trusted contact or a second account).

**Step 3 — get it back.** From the second device: open the status, save it, send it back. Or use
WhatsApp's own share-sheet size preview as a coarse signal.

**Step 4 — measure.** `krystal calibrate check --returned file.mp4` compares:

| Measurement | Inference |
|---|---|
| same dimensions, bitrate within 5 % | pass-through confirmed |
| downscaled to 1080×1920 | resolution gate exists |
| bitrate crushed to ~2 Mbps | status has its own ceiling |
| fps changed, colour shifted | tone-map / CFR path detected |

Output: `device-profile.json` with measured ceilings, which the planner loads automatically.

**Step 5 — verify in normal use.** After every export, the app shows a one-line report:

```
1080×1920 · 30 fps · 3.94 Mbps · 14.8 MB · pass-through likely
```

No competitor tells the user this. It turns a superstition into a measurement.

## 4. Architecture

```
lib/src/
  models.dart      MediaInfo, StatusProfile, Plan
  probe.dart       ffprobe JSON → MediaInfo
  plan.dart        geometry, bitrate, segments
  filters.dart     filter-graph construction (HDR, fill, sharpen)
  encode.dart      ffmpeg invocation, progress, retry-on-overshoot
  segments.dart    scene-aware splitting
  calibrate.dart   chart generation + returned-file analysis
  verify.dart      ffprobe + SSIM report
bin/krystal.dart   CLI
app/               Flutter UI (ffmpeg_kit_flutter_new)
```

The core is pure Dart with no dependencies, so the same planner drives the desktop CLI and the
Android app. `FfmpegRunner` is an interface: `Process.run` on desktop, `FFmpegKit.execute` on Android.

## 5. Why it beats PureStatus

| | PureStatus | Krystal |
|---|---|---|
| Price | ads + watermark + subscription | free, offline |
| Recipe | one fixed preset | per-device measured profile |
| 60 s status | splits at 30 s | 60 s at 2.1 Mbps, or 30 s at 4 Mbps, user's choice |
| Photo | always a video, unexplained | two labelled modes |
| HDR | advertised, unverified | proper tone map or explicit warning |
| Output check | none | ffprobe + SSIM + pass-through estimate |
| Cuts | fixed 30 s | scene-aware |
| Speed | blocking, software-only | background queue, hardware fallback |
| Failure mode | unplayable file after payment | normalised output, verified before export |

## 6. Honest limits

- If WhatsApp re-encodes every status regardless of input, no tool can prevent the second generation.
  Krystal then wins on *input quality* (better downscale, better sharpening, correct colour) and on
  not adding a third generation.
- Literal 4K delivery depends on a resolution gate that may not exist. Calibration answers it; the app
  does not promise it.
- The status viewer is ~1080p wide. Most of the visible gain is cleanliness, not pixel count.

## 7. Roadmap

1. **Engine + CLI** (this repo, now): probe, plan, encode, split, verify, calibrate.
2. **Flutter app**: picker, one-tap encode, share to WhatsApp, background queue, device profile.
3. **Calibration UI**: guided two-phone flow, automatic profile write.
4. **Batch + presets**: per-contact audiences, scheduled posting reminders, watermark-free exports.
5. **Hardware path**: MediaCodec encode for speed, x264 for quality, chosen by content length.
