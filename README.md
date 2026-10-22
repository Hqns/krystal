# Krystal

A WhatsApp Status encoder for Android that delivers the highest quality WhatsApp will
accept **without re-encoding it** — up to 4K, at a fraction of the source size.

Krystal is the successor to PureStatus HD (`com.damtechdesigns.purepixel`), built on
measured device behaviour instead of folklore.

## The finding, in one paragraph

WhatsApp status media passes through **untouched** when its total bitrate sits at or
below roughly **1,800 kbps**, and is re-encoded to 720×1280 above it. Resolution,
duration and file size are not gated: a 2160×3840 file arrived bit-identical at
1,408 kbps, and a 30-second, 5.93 MB file passed. So the product states simply and
executes hard: produce the best-looking file that fits under the gate, hand it over,
and never let WhatsApp touch it again.

## Status

| Area | State |
|---|---|
| Measurement on device | **complete** — Pixel 7a, WhatsApp 2.26.40.76 |
| Core engine (Dart) | **working**, verified on Windows |
| Android application | **not built yet** — next phase |
| Design spec | [`docs/superpowers/specs/2026-10-21-krystal-android-design.md`](docs/superpowers/specs/2026-10-21-krystal-android-design.md) |

## Verified on the desktop

| Input | Output | Result |
|---|---|---|
| `master4k.mp4`, 2160×3840, 47 Mbps | 1440×2560, 1.71 Mbps | SSIM 0.9901 vs ideal, compliant |
| `photo4k.jpg`, 2160×3840 | 2160×3840 still clip, 1.37 Mbps | SSIM 0.9993, `yuv420p`/`tv` |
| A file already under the gate | same file | **SHA-256 identical**, no re-encode |

## Documentation

| Doc | Purpose |
|---|---|
| [`docs/PROJECT.md`](docs/PROJECT.md) | **Living state.** Objective, rules, what is done, what is next |
| [`docs/MEASUREMENTS.md`](docs/MEASUREMENTS.md) | Every probe, the gate, the methodology, how to reproduce |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Modules, pipeline, Android integration plan |
| [`docs/BUILD.md`](docs/BUILD.md) | Toolchain, commands, device quirks, signing |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | Phases and checkboxes |
| [`docs/DECISIONS.md`](docs/DECISIONS.md) | Decision log, including the two thesis reversals |
| [`docs/00-README.md`](docs/00-README.md) | Research index and evidence labels |

## Quick start

```powershell
cd krystal
dart analyze
dart run bin/krystal.dart inspect <file>
dart run bin/krystal.dart make <file> --out <dir>
```

`make` decides on its own whether to hand the file over untouched or encode it. The
reasoning is printed per file; `--json` gives the machine-readable report.
