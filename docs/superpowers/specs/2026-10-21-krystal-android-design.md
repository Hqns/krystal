# Krystal for Android — design specification

Status: approved 2026-10-21 · supersedes §2 and §3 of `docs/03-krystal-design.md`

## 0. What changed and why

This document has been revised twice, both times because a measurement overruled a
guess. Both revisions are recorded here so the reasoning survives.

**Revision one.** The first design rested on "WhatsApp passes video through untouched
below roughly 4.5 Mbps." That was an artifact: a 20 MB file over 36 s *is* 4.44 Mbps,
so the observation is equally explained by "the tool re-encoded to 4.5 Mbps" as by
"the tool did nothing."

**Revision two, 2026-10-22.** The replacement thesis was "the envelope is bytes, not
bitrate — a byte budget divided by duration." Measurement refuted that as well.

A sweep of fourteen posts, total bitrate from 534 to 1,934 kbps, proved:

- At or below 1,785 kbps the file arrives **bit-identical** — video and audio
  elementary-stream MD5s match the source, across three independent samples.
- At or above 1,836 kbps the file is re-encoded to 720×1280.
- Both outcomes are independent of resolution, duration and file size. 2160×3840
  passed at 1,408 kbps. 30 s and 5.93 MB passed. A 1.41 MB file failed at 1,836 kbps
  while a 3.12 MB file passed at 1,635 kbps.

The envelope is a **bitrate gate**, full stop. Everything in §2 follows from it,
including the decision to stop treating 16 MB as the operative constraint.

## 1. Target device and environment

| Item | Value |
|---|---|
| Device | Google Pixel 7a (`lynx`), `arm64-v8a` |
| OS | Android 17, API 37 |
| ADB | wireless TLS, already paired |
| WhatsApp | 2.26.40.76 (`com.whatsapp`) |
| WhatsApp Business | 2.26.40.73 (`com.whatsapp.w4b`) |
| Flutter | 3.47.2, `jdk-dir` = Android Studio JBR 25 |
| Host | Windows 10, ffmpeg 8.1.1, Dart 3.13.2 |

Two WhatsApp installs means calibration can be a **two-account loop on one phone**:
post from Business, view and save from Personal. No second handset required.

## 2. The measured envelope

Every number in this section was measured on the target device, not inferred. The rig is
the two-account loop on one phone: post from WhatsApp Business, then read the delivered
file straight out of
`/sdcard/Android/media/com.whatsapp.w4b/WhatsApp Business/Media/WhatsApp Business Video/Sent/`.
Pass-through was proved, not assumed, by comparing the H.264 elementary-stream MD5 of the
source against the delivered file.

### 2.1 The one number that matters

Status media passes through **a bitrate gate**. It is not a file-size gate, and it is not a
resolution gate.

| Total bitrate | Outcome |
|---|---|
| ≤ 1,785 kbps | **delivered untouched** — bit-identical video and audio |
| ≥ 1,836 kbps | re-encoded to 720×1280 at ~1.6 Mbps |

Observed passes, kbps: 534, 878, 1,295, 1,408 (at 4K), 1,635 (16 s), 1,658 (30 s), 1,684,
1,718, 1,737, 1,785.
Observed failures, kbps: 1,836, 1,861, 1,897, 1,911, 1,934.

The wall therefore sits between 1,785 and 1,836, almost certainly a round 1,800.
**Krystal targets 1,720 kbps total** — 65 kbps under the highest observed pass and 116 kbps
under the lowest observed failure.

What is *not* gated:

- **Resolution.** 2160×3840 passed bit-identically at 1,408 kbps. A real 4K status exists.
- **Duration.** 30 s passed at 1,658 kbps.
- **File size.** 5.93 MB passed. Size never decides on its own — a 3.12 MB / 16 s file passed
  at 1,635 kbps while a 1.41 MB / 7 s file failed at 1,836 kbps.

### 2.2 What happens above the wall

WhatsApp re-encodes to **720×1280**, roughly 1.6 Mbps, usually High profile, strips every
metadata tag and rewrites the container to `mp42`. Scored against an ideal 720p downscale of
the source, a re-encoded delivery reaches **SSIM 0.96**; a file that passes through scores
**0.9999**. The transcode, not the scaling, is the entire loss.

Consequence: an upload strategy that merely changes how *we* downscale is worth nothing.
Every input larger than 720p converged to the same 0.96. The only lever with real leverage is
**staying under the gate.**

### 2.3 Tier 1 — Pass-through

Condition: total bitrate ≤ 1,720 kbps, H.264 8-bit yuv420p, AAC audio, sane container.

Action: **nothing.** If trimming is required, remux with `-c copy`. Never decode and re-encode
a file that already passes — re-encoding it can only lose.

This tier is the product. It is why PureStatus HD worked, and it is the only mechanism by
which any app can hand WhatsApp a 4K file and have it arrive at 4K. The app must detect this
case and refuse to touch the file.

### 2.4 Tier 2 — Stage down

Above the gate the file must be re-encoded, and the whole budget is 1,720 kbps. The only
decision left is how to spend it, and the right answer changes with content. Bits per pixel
per frame at 1,720 kbps and 30 fps:

| Resolution | Pixels | bpp | What it can carry |
|---|---|---|---|
| 2160×3840 | 8.29 M | 0.0069 | stills, near-static screen recordings |
| 1440×2560 | 3.69 M | 0.0155 | slow talk-to-camera, gentle pans |
| 1080×1920 | 2.07 M | 0.0276 | light motion, ordinary handheld |
| 720×1280 | 0.92 M | 0.0622 | general motion — the workhorse |
| 540×960 | 0.52 M | 0.110 | heavy motion, fast cuts, confetti |

A 4K crowd scene at 1,720 kbps is worse than 720p of the same scene at 1,720 kbps. A 4K
photograph is better than 720p of that photograph, because nothing in it moves. So the planner
classifies the content and picks the largest resolution that resolution can actually carry.

The classifier thresholds are engineering defaults, not measurements:

```dart
// mean absolute luma difference between frames, on a 256x256 downscale
motion < 1.0        -> still       (2160x3840)
motion < 4.0        -> near-static (1440x2560)
motion < 10.0       -> light       (1080x1920)
motion < 24.0       -> general     (720x1280)
otherwise           -> heavy       (540x960)
```

These ship as defaults and are refined by a one-time on-device comparison: encode the user's
own clip at two or three candidate resolutions, score each against the source downscale, and
remember which won. That is a real measurement made on real content, and it turns a guess into
a per-device fact.

### 2.5 Encoder settings

Two-pass ABR, because the output must land under a hard number rather than hover near it:

```
-c:v libx264 -preset veryfast
-b:v 1624k                      # 1,720 total minus 96k AAC
-profile:v high -level 5.1      # 5.1 permits 4K; 4.1 does not
-refs 2 -bframes 2
-g 60 -keyint_min 30 -sc_threshold 40
-x264-params aq-mode=3:aq-strength=1.0:deblock=-1,-1:chroma-qp-offset=-2
-color_primaries bt709 -color_trc bt709 -colorspace bt709 -color_range tv
-movflags +faststart -map_metadata -1
```

Filter chain, in order:

```
hqdn3d=1.2:1.2:4:4          # sensor noise is bits spent on something the viewer never wanted
scale=<w>:<h>:flags=lanczos+accurate_rnd+full_chroma_int
smooth-region dither         # only when frame analysis finds large flat areas
format=yuv420p
setsar=1
```

No `unsharp`. Acutance added by us becomes ringing at this bitrate. No `-preset slower`: on ARM
it runs at 2–6 fps for 1080p and turns a 30 s clip into minutes of thermal throttling for 2–4 %
BD-rate.

Two pass, not CRF: CRF wanders and the gate is unforgiving. A file that overshoots 1,800 kbps
is not "slightly worse" — it falls off a cliff to 720×1280.

### 2.6 Verification is mandatory

Every encode is re-probed before it is offered to the user:

```
total_bitrate = format.bit_rate
if total_bitrate > 1_750_000: re-encode at 1_650k, then 1_580k
if still over: refuse to hand off, and say why
```

The app never guesses that it is under the gate. It reads the finished file and checks.

### 2.7 Photos are never posted as photos

Measured on the same rig:

| Source JPEG | Delivered |
|---|---|
| 2160×3840 | 540×960 |
| 1080×1920 | 540×960 |
| 1440×2560 | 607×1080 |

The photo path caps the long edge near 1080 and usually lands at 960. It cannot be negotiated.

A still posted as video is a different story. A 1080×1920 still clip at 534 kbps passed through
**bit-identically**, arriving at 1080×1920 — four times the pixels of the 540×960 the photo path
would have produced, with no JPEG blocking and no chroma subsampling loss.

So: **photos are encoded as still clips, at the highest resolution the gate allows.** A static
image at 2160×3840 costs almost nothing to encode, and 4K geometry is confirmed to pass. Four to
six seconds, silent AAC track, `-tune stillimage`.

### 2.8 What this changes about the product

- The app does not compete with WhatsApp's encoder. It parks underneath it.
- "4K status" is real, but it is a bitrate question, not a resolution setting.
- The photo path is a dead end and the still-clip path is strictly better.
- The share flow must deliver a finished file and instruct the user not to edit it. Any edit
  re-opens WhatsApp's transcoder and the file falls to 720×1280. This is exactly the warning
  PureStatus HD gives, and it is correct.

## 3. Calibration

The measurement loop, and the reason this app can make claims no competitor can.

### 3.1 Chart

`Calibrator.writeChart` writes a clip at the exact geometry and bitrate intended for
shipping, sized to fit under the cap. The current chart is 17 MB at 4K and therefore
unpostable — a bug. Corrected to a fixed bitrate target with a hard size check.

The chart carries: a resolution grid, a zone plate, colour bars, a moving element for
motion compensation, a gradient ramp for banding, and a per-frame frame number for
temporal alignment.

### 3.2 Retrieval — two independent paths

**Path A, WhatsApp Web.** Log into `web.whatsapp.com` on the host, play the status,
then in the console:

```js
const v = document.querySelector('video');
const r = await fetch(v.src);
const b = await r.blob();
// save via a download link; the blob is the decrypted media as delivered
```

This yields the exact bytes whatsapp delivered to a viewer. No second account.

**Path B, ADB from the second install.** Post from Business, open from Personal,
save the status, then pull the saved file:

```
adb shell content query --uri content://media/external/images/media --projection _id:_data
adb pull /sdcard/Android/media/com.whatsapp/WhatsApp/Media/WhatsApp\ Statuses/<file>
```

Path B is more faithful — it is the file as stored by the receiver's WhatsApp — and
is the primary method when both installs are on the same phone.

### 3.3 Measurement

```
sha256(chart) == sha256(returned)   → pass-through, proven
```

That single comparison replaces the previous heuristic, which could not distinguish
pass-through from a re-encode that happened to land near the source bitrate.

When the hashes differ, the report diffs:

| Signal | Inference |
|---|---|
| `tkhd` width/height changed | resolution gate at the returned size |
| `btrt` maxBitrate / avgBitrate | the encoder's own target |
| SPS VUI `bit_rate_value_minus1` | HRD-signalled ceiling |
| `stss` sync-sample spacing | GOP rebuilt vs preserved |
| `©too` / `encoder` tag | which encoder produced it |
| `stts` deltas | frame rate changed |
| `colr` atom | colour tags stripped or rewritten |

Plus SSIM against the chart, and a per-region QP estimate from the decoded frames so
the app can say *where* the damage landed, not just how much.

### 3.4 Determinism check

Post the identical file five times and hash each return. If the outputs are not
byte-identical, the transcoder is not deterministic, and per-device calibration must
optimise for **margin** (a quality floor that survives jitter) rather than a precise
threshold. The app records which regime the device is in and adjusts its advice
accordingly. This check runs once, on first calibration, and its result is stored.

### 3.5 Device profile

```json
{
  "version": 1,
  "measuredAt": "2026-10-21T…",
  "device": { "model": "Pixel 7a", "sdk": 37, "whatsapp": "2.26.40.76" },
  "ceiling": { "width": 1080, "height": 1920, "maxBytes": 16000000 },
  "passThrough": { "video": false, "photo": true },
  "deterministic": true,
  "ssim": 0.9931,
  "notes": ["4K downscaled to 1080×1920", "GOP rebuilt", "colour tags preserved"]
}
```

Keyed by `(model, sdk, whatsappVersion)`. A WhatsApp update invalidates the profile and
the app re-runs calibration rather than silently regressing.

## 4. Application architecture

```
krystal/                       existing package, patched in place
  lib/src/ffmpeg.dart          + abstract FfmpegRunner, Ffmpeg extends it
  lib/src/verify.dart          Process.start → ffmpeg.runCapture   [blocker]
  lib/src/models.dart          + StatusProfile.fromJson, MediaInfo.toJson
  lib/src/encode.dart          + completedSegments, colour tags, preset override
  lib/src/probe.dart           Ffmpeg → FfmpegRunner
  lib/src/calibrate.dart        Ffmpeg → FfmpegRunner, size-capped chart
  lib/src/plan.dart            remove hard bitrate ceiling
  lib/src/filters.dart         denoise, contrast, SAR-aware scaling, no upscale

app/
  lib/core/runners.dart        platform switch
  lib/core/runner_android.dart FfmpegKitRunner
  lib/domain/job_spec.dart     JobSpec, QualityPreset, PhotoMode
  lib/domain/job.dart          EncodeJob, JobState
  lib/domain/job_store.dart    atomic jobs.json
  lib/domain/encode_queue.dart single-flight worker, checkpointed
  lib/domain/job_reconciler.dart cold-start repair
  lib/domain/device_profile.dart
  lib/ui/                      home, queue, job, calibration, settings
  android/…/EncodeService.kt   foreground service
  android/…/ShareBridge.kt     FileProvider share
```

`FfmpegRunner` is the seam: two methods (`run`, `runCapture`) plus derived
capabilities (`probe`, `sceneCuts`, `hasZscale`, `nullSink`). Desktop implements them
with `Process.start`; Android with `FFmpegKit.executeWithArgumentsAsync`. The core
never learns which one it is talking to.

**State:** Riverpod, one `Notifier<JobsState>` over an immutable list. The encode queue
is an app-lifetime object, not widget state, because it must survive navigation and be
readable from a service callback.

**Concurrency:** one job at a time, always. Two concurrent x264 encodes halve each
other's throughput and double the thermal load.

**Persistence:** `<appSupport>/krystal/jobs.json`, written as `jobs.json.tmp` + rename
so a kill mid-write cannot corrupt it. Progress flushed on state transitions and every
2 s, not on every statistics tick.

**Resume:** segment granularity. `completedSegments` is the only state that matters;
a re-plan reproduces byte-identical boundaries because `sceneCuts` and `source` are
frozen into the spec at first plan.

**Android specifics that are non-negotiable:**

- `executeWithArgumentsAsync` (argv), never `execute(String)`. The string API strips
  quotes, so `select='gt(scene,0.28)'` reaches avfilter as `select=gt(scene,0.28)` and
  the comma becomes a chain separator.
- Strip `-progress` and `-nostats` from the argv. ffmpeg-kit injects its own progress
  FIFO; a second one takes over and progress freezes at 0 % while the encode runs.
- `-preset slower` must never reach a phone. `JobSpec` carries a mobile preset override.
- Two-pass is disabled on Android: the pass log lives in `Directory.systemTemp`, which
  is not reliably writable there.
- Foreground service type `mediaProcessing` on API 35+, `dataSync` on 34, plus a
  `PARTIAL_WAKE_LOCK` — a foreground service alone does not keep the CPU awake.
- Share via `FileProvider` with `clipData` **and** `FLAG_GRANT_READ_URI_PERMISSION`.
  `file://` throws `FileUriExposedException` at targetSdk ≥ 24.
- Outputs live in `getApplicationSupportDirectory()`, not documents — share_plus's
  provider cannot serve `app_flutter`.

## 5. Error handling

| Failure | Behaviour |
|---|---|
| Source missing after resume | job fails with the path and a re-pick action; other jobs continue |
| Process killed mid-encode | cold start flips `running` → `interrupted`, keeps finished segments, re-queues |
| Output exceeds byte cap | re-encode at 90 % of target, once; second failure surfaces a report |
| Encode slower than 0.3× realtime for 10 s | abort, re-plan at the next lower profile, tell the user |
| `zscale` unavailable | warn, use `colorspace`, mark output "HDR flattened" |
| HEIC / 10-bit / 108 MP photo | pre-decode via `ImageDecoder` to an 8-bit JPEG before ffmpeg sees it |
| WhatsApp not installed | share falls back to the system chooser, never throws |
| Calibration file unreadable | report which probe field failed, do not guess |

## 6. Testing

**Unit (Dart, no device):** planner arithmetic across durations, tier selection,
segment boundary clamping, budget derivation, `StatusProfile` round-trip.

**Golden encode (Windows, ffmpeg):** synthetic clips at 10/30/60 s, 4K, 720p, HDR,
anamorphic, mono, silent. Assert output geometry, bitrate ceiling, colour tags,
segment count, and SSIM against the filtered reference.

**Device integration (Pixel 7a):** probe a real camera clip, encode, share, post,
retrieve, hash, compare. The end-to-end test is the calibration flow itself.

**Regression:** the SSIM-vs-segment bug is fixed by applying `-ss <segment.start>` to
the reference input; a test with a two-segment split must catch any reappearance.

## 7. Build order

0. Flutter project, `minSdk 24`, `compileSdk 36`, Java 17, `ffmpeg_kit_flutter_new`,
   proof that `getFFmpegVersion()` returns. *(Environment already satisfies this.)*
1. Core patches, `dart analyze` clean, desktop CLI still green. *(Done: gate model,
   motion classifier, pass-through hand-over, two-pass ABR, retry-on-overshoot.)*
2. Queue, store, progress, report — running on Windows desktop.
3. Android foreground service, first real encode on the Pixel.
4. Share via FileProvider.
5. Photos, EXIF, HEIC.
6. Calibration UI with both retrieval paths.
7. HDR, scene-aware split, polish.

Step 2 is the leverage: the entire app is demoable on the host before an APK exists.

## 8. Out of scope

- Posting to status programmatically. Not a public API; any such trick is unstable and
  the app will not depend on one.
- Automatic status posting. The user posts; the app prepares.
- iOS. Different pipeline, different constraints.
- Any claim about 4K delivery. The 4K claim is no longer a claim: it was measured.

## 9. What the measurement settled

1. Does WhatsApp preserve 2160×3840? **Yes.** A real 4K status arrived bit-identical
   at 1,408 kbps.
2. Is the byte cap 16,000,000 or 16 MiB? **Not the operative limit.** A 5.93 MB file
   passed; bitrate decides, not bytes.
3. Is the transcode deterministic run to run? Not re-tested once the gate was found.
   No longer load-bearing: the app never relies on what the re-encode does.
4. Does the video path retain more photo detail than the JPEG path? **Yes.** The
   photo path caps near 1080 and usually lands at 960; a still clip passes at
   1080×1920 and at 2160×3840.
5. Is there a bitrate gate independent of the byte budget? **Yes**, between 1,785 and
   1,836 kbps.
6. Does posting to status and forwarding behave differently from a fresh post? Open,
   and not load-bearing for the first release.

Everything else in this document is now an engineering decision rather than an
open question.
