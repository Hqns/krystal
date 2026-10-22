# Krystal — research index

Working notes behind a WhatsApp Status encoder that beats PureStatus HD.

| File | What it covers |
|---|---|
| `01-whatsapp-status-pipeline.md` | What actually happens to a status upload, with evidence and confidence levels |
| `02-purestatus-teardown.md` | What PureStatus does, how it is built, where it fails (748 scraped reviews) |
| `03-krystal-design.md` | The recipe, the product, and why it wins |

Evidence labels used throughout:

- **OBSERVED** — measured directly, reproducible.
- **REPORTED** — credible user/developer report, not independently reproduced here.
- **INFERRED** — follows from architecture or code behaviour, not directly measured.
- **UNKNOWN** — open question; the product must measure it on-device.

The single most important architectural fact: **WhatsApp media is end-to-end encrypted, so Meta's
servers cannot re-encode it.** Every lossy decision is made by the sender's phone before upload.
That is why a pre-compression tool can win at all — and why the exact settings of the sender's
transcoder are the whole game.
