# The WhatsApp Status media pipeline

Everything a status encoder needs to know, separated by how well it is known.

## 1. Where the quality is lost

WhatsApp media is encrypted on the sender's device and decrypted on the recipient's. The blob that
arrives is the blob that was uploaded. Meta's servers store and forward it; they do not transcode it,
because they cannot read it. **[INFERRED — follows from the E2E architecture]**

That leaves exactly one lossy stage: the sender's own media pipeline.

```
gallery file ──► WhatsApp picker ──► [ transcode? ] ──► encrypt ──► CDN ──► recipient
                                        │
                                        └── this is the only place quality dies
```

Two consequences:

1. A file that already satisfies WhatsApp's transcode conditions can pass through untouched.
2. If it does not pass, the phone re-encodes it with a fast, low-quality encoder — often a hardware
   MediaCodec H.264 encoder with poor rate control — and that is the version everyone sees.

This is why "send it as a document" preserves quality (documents bypass the media pipeline entirely)
and why forwarding from a chat stopped helping: the status composer still runs its own transcode on
whatever enters it. **[REPORTED — r/whatsapp, Oct 2025: "WhatsApp now re-encodes Status media itself,
on your phone, no matter which path it came from"]**

## 2. The three status formats

| Type | Pipeline | Quality outcome |
|---|---|---|
| Text status | none | lossless |
| Photo status | decode → resize → JPEG re-encode | heavily degraded, resolution-capped |
| Video status | decode → scale → H.264 + AAC re-encode | degraded, but far less than photos |

Photo status is the worst path in the app. It is a full JPEG generation at a reduced edge length,
which is why a 12 MP camera photo looks soft and blocky the moment it becomes a status. Video status
gets a real encoder with a bitrate budget, so the same photo delivered as a 4-second still clip looks
sharper than it does as a photo status. That asymmetry is the entire basis of the "photo uploader"
feature in PureStatus and its competitors — their store listing admits it: *"If sent in chats, it will
appear as a video."* **[OBSERVED — Play Store listing text]**

## 3. The transcode decision

The best public measurement comes from a 2022 r/whatsapp thread where a user bisected the threshold
by varying HandBrake's 2-pass ABR and watching the estimated size in the share sheet. **[REPORTED]**

Findings from that thread:

- x264 + AAC input survives without re-encode; x265 input is **always** re-encoded.
- The decisive variable is **average bitrate**, not file size.
- ~4.5 Mbps ABR was the highest that passed at 1080p.
- A 19 MB / 33 s / 1080p file passed intact — larger than the supposed 16 MB limit.
- A 23 MB / 3 min / 480p / 1 Mbps file also passed intact.
- The received file was byte-identical in stream data; only container metadata differed.

The last point matters: pass-through is real, not "re-encoded gently". If the conditions are met, the
recipient gets your exact bitstream.

Known and suspected conditions for pass-through:

| Condition | Status | Confidence |
|---|---|---|
| H.264 video, AAC audio | required | REPORTED |
| Average bitrate ≤ ~4.5 Mbps | required at 1080p | REPORTED |
| Resolution ≤ target | likely | INFERRED |
| Frame rate ≤ 30 | likely | INFERRED |
| 8-bit 4:2:0, SDR BT.709 | likely | INFERRED |
| File ≤ 16 MB | **not** decisive for chat | REPORTED |
| Duration ≤ 60 s | for status | REPORTED |

Status may use a different `TranscoderOptions` object than chat — lower bitrate ceiling, hard 16 MB
cap, 60 s limit. Nobody has published those constants. **UNKNOWN** — this is the number the product
must measure on the actual device.

## 4. The limits in 2026

| Limit | Value | Confidence |
|---|---|---|
| Status video duration | 60 s (WhatsApp FAQ still cites 90 s) | REPORTED |
| Status file size | 16 MB | REPORTED |
| Status resolution ceiling | 1080 × 1920 | REPORTED / INFERRED |
| Status frame rate | 30 fps | INFERRED |
| Chat pass-through bitrate | ~4.5 Mbps | REPORTED (one careful tester) |
| HD toggle for status | does not exist — official FAQ: "HD media isn't currently available for status updates" | OBSERVED |
| WhatsApp Web status posting | not supported natively | REPORTED |

The 16 MB and 4.5 Mbps limits interact badly, and this explains a design choice in every competitor:

```
30 s × 4.5 Mbps = 16.9 MB  →  just over the cap
30 s × 4.2 Mbps = 15.8 MB  →  fits
60 s × 4.2 Mbps = 31.5 MB  →  does not fit
60 s × 2.1 Mbps = 15.8 MB  →  fits, but half the bits per second
```

That is why PureStatus splits at 30 seconds even though WhatsApp supports 60. It is not a limitation
of WhatsApp; it is arithmetic. A better tool makes this trade-off explicit instead of hiding it.

## 5. Why 4K, 60 fps and HDR look *worse*

Counter-intuitive but consistent across reports: feeding WhatsApp a 4K/60/HDR file produces a softer
status than feeding it a clean 1080p/30/SDR file. **[REPORTED — r/whatsapp, 2026]**

Three separate mechanisms:

1. **Downscale before encode.** WhatsApp must resize 2160×3840 to its ceiling first. Its scaler is a
   fast one (bilinear-class, often on the GPU) with no detail preservation step. Your 4K detail is
   thrown away by a worse resampler than the one you could run yourself.
2. **HDR tone mapping.** 10-bit PQ/HLG BT.2020 content has to become 8-bit SDR BT.709. If the path
   is naive, highlights clip and colours desaturate. Double conversion also costs a generation.
3. **Frame-rate decimation.** 60 → 30 fps by dropping frames produces uneven motion; motion-blurred
   frames get sampled at the wrong instants.

So "upload 4K to get 4K" is backwards. The winning move is to hand WhatsApp a file that is already
at its target geometry, with detail restored after the downscale.

## 6. What "4K status" can actually mean

There are three different promises hiding behind that phrase:

| Interpretation | Feasible? | How |
|---|---|---|
| **A. Literal 2160×3840 delivery** | Only if WhatsApp passes it through | Depends on whether the pass-through check is bitrate-only or also resolution-gated. **UNKNOWN.** Calibration decides. |
| **B. 4K-sourced, supersampled 1080p** | Yes, always | Downscale with Lanczos, restore acutance, encode at the top of the bitrate budget. Visibly sharper than a native 1080p upload. |
| **C. 4K stills delivered as video** | Plausible | A still has almost no temporal information, so 2160×3840 at 4 Mbps is close to lossless. If the resolution gate is absent, a 4K photo survives as 4K. |

The honest product statement is B by default, A/C when calibration proves the device allows it.

Also worth stating plainly: a phone status is displayed on a ~1080p-wide viewport. Beyond roughly
1080×1920 there is very little visible gain on the device itself — the gain from 4K is in *how clean*
the 1080p is, not in pixel count.

## 7. Display reality

A status is rendered full-screen, edge to edge, at the panel's native resolution (1080×2400,
1440×3200, etc.). A 1080×1920 upload is therefore upscaled and cropped slightly on most phones.
Artifacts are magnified because there is no letterboxing and no downscale to hide them.

This is why the perceptually important targets are:

- no blocking or banding in gradients (the sky problem),
- clean edges on text and faces,
- stable grain instead of moving blotches,
- correct colour (no HDR washout),
- no judder from frame-rate conversion.

Bitrate buys the first three; colour management buys the fourth; fps handling buys the fifth.

## 8. Failure modes that make a status unplayable

These are the bugs behind "output cannot be played" reviews:

| Cause | Symptom |
|---|---|
| Odd width/height | encoder refuses or player shows green |
| 10-bit / 4:2:2 / 4:4:4 output | black screen on many Android decoders |
| HEVC or AV1 output | re-encoded by WhatsApp, or refused |
| Non-AAC audio (Opus, Vorbis, PCM) | video plays silent or fails |
| VFR timestamps | stutter, wrong duration, desync |
| Rotation metadata left in | sideways status |
| `moov` atom at end | slow start, sometimes "corrupt" |
| Bitrate spike above level limit | decoder drops frames |

A production encoder must normalise all of these before writing a single byte.

## 9. What we control, and what we do not

**Controlled:**

- geometry (exact 1080×1920 or device-native),
- resampling quality and sharpening,
- colour conversion and tone mapping,
- encoder, profile, level, GOP, rate control,
- container, metadata, faststart,
- segment boundaries,
- the bitrate we present to WhatsApp's decision function.

**Not controlled:**

- whether WhatsApp decides to re-encode,
- its encoder's quality if it does,
- the recipient's screen and decoder,
- server-side downscaling for very large images (if any).

The product therefore has to do two things well: produce the best possible *input*, and *measure* what
the device does with it so the next file is better. That second half is what nobody else ships.

## 10. Open questions the app must answer by measurement

1. Does the status transcoder re-encode even when the file meets chat pass-through conditions?
2. Is the pass-through gate bitrate-only, or does it also cap resolution?
3. What is the status bitrate ceiling and the real file-size ceiling?
4. Does a 2160×3840 still clip survive as 2160×3840?
5. Is 60 s accepted at 2.1 Mbps, or is 30 s the practical maximum?
6. Does HDR get tone-mapped or clipped on this device?

Each maps to one calibration run. See `03-krystal-design.md`.
