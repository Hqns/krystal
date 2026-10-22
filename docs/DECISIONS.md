# Decision log

Each entry records a decision, the evidence behind it, and what it costs. Superseded
decisions stay in the log — the reversals are the most valuable part of the record.

---

## D001 — Pass-through first

**Decision.** If a file already satisfies the delivery envelope, hand it over
byte-for-byte (`File.copy`). Never decode it.

**Why.** Measured: a passing file arrives bit-identical, SSIM 0.9999 against the
source. Any re-encode, however good, is strictly worse and costs battery.

**Cost.** The app must be able to detect the envelope accurately. A false negative
means an unnecessary encode; a false positive means WhatsApp re-encodes anyway.

---

## D002 — The envelope is a bitrate gate

**Status.** Supersedes the earlier "byte budget ÷ duration" thesis.

**Decision.** Treat **~1,800 kbps total** as the wall. Target 1,720 kbps.

**Why.** Fourteen probes from 534 to 1,934 kbps: everything at or below 1,785 arrived
untouched; everything at or above 1,836 was re-encoded. Resolution, duration and file
size were ruled out directly — 2160×3840 passed, 30 s passed, 5.93 MB passed, and a
1.41 MB file failed while a 3.12 MB file passed.

**Cost.** The 16 MB byte cap is no longer the operative constraint for media under
about 82 seconds at the target bitrate. It is kept only as a guard.

**Evidence.** [`MEASUREMENTS.md`](MEASUREMENTS.md) §3–4.

---

## D003 — Photos are posted as still clips

**Decision.** A photo becomes a short silent video at its native resolution, not a
JPEG.

**Why.** Measured photo path: 2160×3840 → 540×960, 1440×2560 → 607×1080. A still clip
at 2160×3840 encodes at 1.37 Mbps and passes the gate. That is **16× the pixels** of
the 540×960 delivery, without JPEG blocking.

**Cost.** Photos become 3–6 second statuses rather than stills, and the user must not
edit them.

---

## D004 — Resolution follows motion

**Decision.** Pick the long edge from a motion score: still 3840, near-static 2560,
light 1920, general 1280, heavy 960.

**Why.** At a fixed 1,720 kbps, bits per pixel per frame is the whole quality story.
4K at 1.72 Mbps is 0.0069 bpp — fine for a photograph, ruinous for a crowd scene.

**Cost.** The thresholds are **DEFAULT** values, not measurements. They will be
refined on real footage.

---

## D005 — Two-pass ABR, not CRF

**Decision.** Default to two-pass ABR at 1,624k video + 96k AAC.

**Why.** CRF wanders. A single-pass encode was measured to overshoot a target by about
8 %, and an overshoot does not degrade gracefully — it falls off a cliff to 720×1280.
Two-pass costs one extra decode and buys certainty.

**Cost.** Roughly double the encode time. Mitigated by `--single-pass` for previews.

---

## D006 — Preserve source aspect

**Decision.** Fit inside a box whose long edge comes from D004. Do not force 9:16.

**Why.** The earlier design used a 1080×1920 canvas with blur bars. Those bars are
pixels the encoder must spend bits on, and they change how the status looks.

**Cost.** Statuses of different aspect ratios look different from each other. That is
correct behaviour.

---

## D007 — Never upscale

**Decision.** `scale = min(1, target / source_long_edge)`.

**Why.** Upscaling spends bits on invented detail and cannot recover sharpness. A
720p source stays 720p.

**Cost.** None that matters.

---

## D008 — The app prepares, the user posts

**Decision.** No programmatic status publishing.

**Why.** There is no public API. Any trick that works today is unstable, unsignable
by a normal app, and breaks silently on the next WhatsApp release.

**Cost.** One extra tap for the user, and the "do not edit" instruction is mandatory.

---

## D009 — One Dart core, two runners

**Decision.** Keep the engine free of Flutter and Android, behind an `Ffmpeg`
abstraction. The desktop CLI is a first-class runner.

**Why.** Every measurement and every regression can be reproduced on the host in
seconds. The phone is the last mile, not the development loop.

**Cost.** Some process-handling code must exist twice: `Process.start` on desktop,
FFmpegKit on Android.

---

## D010 — Verification is mandatory

**Decision.** Re-probe every output. Above 1,785 kbps, re-encode at 0.94×, then 0.88×,
then warn honestly.

**Why.** The gate is unforgiving and the encoder does not always respect its target,
especially on a thermally throttled phone.

**Cost.** Extra probes (cheap) and occasional repeat encodes (expensive but rare).

---

## D011 — Git from here on

**Decision.** The workspace is a repository. Every completed unit ends in a commit with
a conventional message. Media stays on disk, outside the repo.

**Why.** The measurement history and the two thesis reversals are the most valuable
artefacts in the project; they must not be lost to a wipe.

**Cost.** Discipline. A `dart analyze` gate before commits touching `krystal/`.

---

## D012 — Debug signing until release

**Decision.** Ship debug-signed APKs during development. Generate the release keystore
only when distribution is real.

**Why.** Nothing is being distributed yet, and a keystore password is the owner's to
choose, not the agent's.

**Cost.** None until release.

---

## D013 — Geometry is display geometry

**Decision.** Every size decision uses `displayWidth` / `displayHeight`, with the
display matrix normalised to 0/90/180/270 first.

**Why.** A real WhatsApp clip carried `rotation=-90`. The first version only checked
`90 || 270`, treated a portrait video as 1920×1080, and produced a sideways 1280×720
file. SSIM against the source collapsed to 0.23 — a failure that no synthetic test
caught. After the fix the same clip encodes at 720×1280 and scores 0.974.

**Cost.** None; it is a correctness rule.

---

## D014 — Application id is `com.hanspxl.myshine`

**Decision.** Ship under `com.hanspxl.myshine`, not the DamTech namespace.

**Why.** The owner chose the id. Changing it before the first install costs minutes;
after release it creates a second app and strands data.

**Cost.** The Kotlin package, the FileProvider authority and every store record follow
the id.
