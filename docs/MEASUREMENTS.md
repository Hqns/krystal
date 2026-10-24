# Measurements

Every number here was produced on the device. Nothing in this file is inferred,
estimated, or copied from a forum. Where something is still a guess it is marked
**DEFAULT**, not **OBSERVED**.

Measured: **2026-10-22**.

## 1. Rig

| Item | Value |
|---|---|
| Device | Google Pixel 7a (`lynx`), arm64-v8a |
| OS | Android 17, API 37 |
| WhatsApp | 2.26.40.76 (`com.whatsapp`) |
| WhatsApp Business | 2.26.40.73 (`com.whatsapp.w4b`) |
| Connection | wireless ADB (TLS), already paired |
| Desktop encoder | ffmpeg 8.1.1 essentials (no `zscale`) |

Two WhatsApp installs on one phone make a **two-account loop**: post from Business,
read the delivered file back. No second handset is needed.

## 2. Method

1. Encode a probe with ffmpeg on the desktop, two-pass ABR at an exact target bitrate.
2. Push it to `/sdcard/Download/krystal/` and rescan MediaStore so it appears in the
   picker.
3. Post it to Status from **WhatsApp Business**.
4. Pull the delivered file out of:
   `/sdcard/Android/media/com.whatsapp.w4b/WhatsApp Business/Media/WhatsApp Business Video/Sent/`
5. Compare the H.264 elementary stream of source and delivery:

```bash
ffmpeg -i file.mp4 -map 0:v -c copy -f md5 -
```

Equal MD5 means **WhatsApp did not decode the video at all**. The container is
rewritten (metadata stripped, `mp42` brand), so the delivered file is typically
**117 bytes smaller**. That constant delta is itself a pass-through signature.

Audio is checked the same way with `-map 0:a`.

## 3. The gate

Total bitrate means `format.bit_rate`, video plus audio.

| Total bitrate | Outcome | Confidence |
|---|---|---|
| ≤ 1,785 kbps | delivered **bit-identical** | OBSERVED |
| ≥ 1,836 kbps | re-encoded to 720×1280 | OBSERVED |

Observed passes (kbps): **534, 878, 1,295, 1,408, 1,635, 1,658, 1,684, 1,718, 1,737, 1,785**

Observed failures (kbps): **1,836, 1,861, 1,897, 1,911, 1,934**

The wall is therefore between 1,785 and 1,836, almost certainly a round **1,800**.
Krystal targets **1,720 kbps total** — 65 kbps under the highest observed pass and
116 kbps under the lowest observed failure.

Pass-through was proven on `P3`, `W1`–`W4`, `X3`, `Y1`–`Y3`, `Z1`–`Z3`, with both
video and audio MD5s matching.

### Named results

| Probe | Geometry | Length | Total | Result |
|---|---|---|---|---|
| `P3` | 1080×1920 still clip | 4 s | 534 kbps | bit-identical |
| `Z1` | **2160×3840** | 7 s | 1,408 kbps | **bit-identical** |
| `Z2` | 1440×2560 | 7 s | 1,718 kbps | bit-identical |
| `Z3` | 1440×2560 | 30 s | 1,658 kbps | bit-identical, 5.93 MB |

## 4. What is *not* gated

| Dimension | Evidence |
|---|---|
| Resolution | 2160×3840 passed at 1,408 kbps |
| Duration | 30 s passed at 1,658 kbps |
| File size | 5.93 MB passed; a 1.41 MB file failed at 1,836 kbps |

Size never decides on its own. A 3.12 MB / 16 s file passed at 1,635 kbps while a
1.41 MB / 7 s file failed at 1,836 kbps. **Bytes are not the envelope. Bitrate is.**

## 5. What happens above the wall

WhatsApp re-encodes to **720×1280**, about 1.6 Mbps, usually High profile, strips all
metadata and rewrites the container to `mp42`.

Scored against an ideal 720p downscale of the source:

| Delivery | SSIM |
|---|---|
| Re-encoded by WhatsApp | **0.96** |
| Passed through untouched | **0.9999** |

The transcode, not the scaling, is the entire loss. Every upload strategy that merely
changes how *we* downscale converges to the same 0.96.

## 6. The photo path is dead

| Source JPEG | Delivered |
|---|---|
| 2160×3840 | 540×960 |
| 1080×1920 | 540×960 |
| 1440×2560 | 607×1080 |

The photo path caps the long edge near 1080 and usually lands at 960. It cannot be
negotiated from the client side.

A **still posted as video** behaves completely differently: a 1080×1920 still clip at
534 kbps arrived bit-identically at 1080×1920, and a 2160×3840 still clip was verified
to encode at 1.37 Mbps with SSIM 0.9993.

## 7. Encoder evidence (desktop)

| Input | Output | Result |
|---|---|---|
| `master4k.mp4` 2160×3840, 47 Mbps, 8 s | 1440×2560, 1.71 Mbps, 1.7 MB | SSIM 0.9901, compliant |
| `photo4k.jpg` 2160×3840 | 2160×3840 still, 4 s, 1.37 Mbps | SSIM 0.9993, `yuv420p` / `tv` |
| file already under the gate | same file | SHA-256 identical |

Two-pass ABR is required. A single-pass encode overshoots the target by about 8 %,
which is enough to fall off the gate.

## 8. Repro commands

```powershell
# probe a file
ffprobe -v error -print_format json -show_format -show_streams <file>

# prove pass-through
ffmpeg -v error -i <source> -map 0:v -c copy -f md5 -
ffmpeg -v error -i <delivered> -map 0:v -c copy -f md5 -

# pull the delivered status file
adb -s <serial> pull "/sdcard/Android/media/com.whatsapp.w4b/WhatsApp Business/Media/WhatsApp Business Video/Sent/VID-20261022-WA0025.mp4" .

# make the pushed file visible to WhatsApp's picker
adb -s <serial> shell content call --uri content://media --method scan_volume --arg external_primary
```

## 9. Real footage, 2026-10-22

Pulled from the phone's own gallery, not generated:

| Clip | Source | Motion | Class | Output | SSIM |
|---|---|---|---|---|---|
| `real_screen_portrait` | 1080×2400, 20.5 s, 41.0 MB | 2.96 | near-static | 1080×2400, 1.68 Mbps, 4.30 MB | 0.976 |
| `real_screen_landscape` | 2400×1080, 17.4 s, 25.7 MB | 2.73 | near-static | — | — |
| `real_screen_short` | 1080×2400, 8.3 s, 14.0 MB | 8.06 | light | 864×1920 planned | — |
| `real_wa_1080p` | 1080×1920, 6.3 s, 2.6 MB | 12.60 | general | 720×1280, 1.70 Mbps, 1.35 MB | 0.974 |
| `real_photo_mp` | 2268×4032 JPEG, 9.2 MB | 0.00 | still | 2160×3840, 1.54 Mbps, 0.77 MB | 0.934 |

Two findings that only real footage could produce:

1. **Screen recordings land in near-static** (2.7–3.0), so the ladder keeps them at
   native resolution. A 41 MB clip becomes 4.3 MB with no geometric loss.
2. **Display-matrix rotation was being ignored.** `real_wa_1080p` carries
   `rotation=-90`; the first encode produced a sideways 1280×720 from a portrait
   source and scored SSIM 0.23 against it. Rotation is now normalised to
   0/90/180/270 and every geometry decision uses the display dimensions. The
   corrected encode is 720×1280 and scores 0.974.

The photo path works on a real camera JPEG but is not yet as clean as the synthetic
case: 0.934 at 2160×3840. Still-clip tuning is open.

## 10. On-device app and delivered statuses, 2026-10-23

Three files prepared on the desktop were pushed to `Download/krystal` and
`Movies/Krystal`, indexed by MediaStore, and posted to **WhatsApp Business** status
from the phone's gallery. The delivered copies were pulled from
`.../WhatsApp Business Video/Sent/` and compared stream by stream:

| Delivered | Resolution | Bitrate | Size in → out | Video MD5 | Audio MD5 |
|---|---|---|---|---|---|
| `VID-20261023-WA0006` | 1080×2400 | 1,603 kbps | 4,299,507 → 4,288,715 | identical | identical |
| `VID-20261023-WA0007` | 1280×720 | 1,611 kbps | 1,357,060 → 1,353,572 | identical | identical |
| `VID-20261023-WA0005` | 2160×3840 | 1,526 kbps | 770,413 → 767,536 | identical | identical |

WhatsApp rewrites container metadata (2.8–10.8 KB smaller) but does not touch the
H.264 or AAC streams. A 4K still clip survives as 4K.

The same day, the Flutter app ran its first on-device encode through FFmpegKit on the
Pixel 7a. Source: a 66.2 s gallery video (motion class *general*).

| Output | Resolution | Duration | Video bitrate | Size |
|---|---|---|---|---|
| `..._krystal_p1.mp4` | 720×1280 | 31.9 s | 1,604 kbps | 6.83 MB |
| `..._krystal_p2.mp4` | 720×1280 | 34.3 s | 1,595 kbps | 7.28 MB |
| `483994_krystal_still.mp4` | 886×1918 | 4.0 s | 1,473 kbps | 0.74 MB |

All three are under the 1,785 kbps wall. The share sheet handed the first part to
WhatsApp through the FileProvider URI (`ACTION_SEND`, `video/mp4`, `ClipData`), which
WhatsApp accepted.

## 11. Caveats

- One device, one WhatsApp build. The gate is a client-side constant and is expected
  to hold across devices, but that is **INFERRED**, not measured.
- Probe clips were synthetic (`testsrc2`) or stills. The motion classifier has now
  seen real gallery footage and produced the expected classes, but the thresholds are
  still tuned on a small sample.
- Statuses expire after about 24 h and `.Statuses` prunes itself. Diff by filename,
  never by count.
- The delivered file in `Sent/` is the ground truth. Viewing the status in the other
  account is not needed and adds noise.
