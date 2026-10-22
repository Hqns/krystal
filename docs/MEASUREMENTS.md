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

## 9. Caveats

- One device, one WhatsApp build. The gate is a client-side constant and is expected
  to hold across devices, but that is **INFERRED**, not measured.
- Probe clips were synthetic (`testsrc2`) or stills. Real footage has not yet been
  through the rig; the motion classifier is therefore still a **DEFAULT**.
- Statuses expire after about 24 h and `.Statuses` prunes itself. Diff by filename,
  never by count.
- The delivered file in `Sent/` is the ground truth. Viewing the status in the other
  account is not needed and adds noise.
