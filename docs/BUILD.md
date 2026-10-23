# Build and environment

## 1. Toolchain as verified on this machine

| Tool | Version / path | Notes |
|---|---|---|
| Flutter | 3.47.2 stable, `C:\flutter` | Dart 3.13.2 |
| Dart | 3.13.2 | on PATH |
| Android SDK | `C:\Users\Sarafina001\AppData\Local\Android\Sdk` | platform android-37, build-tools 36.0.0 |
| JDK used by Flutter | `C:\Program Files\Android\Android Studio\jbr` | OpenJDK 25 — correct one |
| JDK on PATH | 1.8.0_481 | **wrong**, ignore it; Flutter is pinned to the JBR |
| ffmpeg / ffprobe | 8.1.1 essentials | no `zscale` on the desktop build |
| Git | 2.53.0 | `Kinange0 <kinange000@gmail.com>` |
| Device | Pixel 7a, wireless ADB | `adb-38091JEHN08212-3AMy3s._adb-tls-connect._tcp` |

## 2. Known environment issues

1. **Two `adb` binaries.** `C:\scrcpy\adb.exe` shadows the SDK one. Use the full SDK
   path in scripts:
   `C:\Users\Sarafina001\AppData\Local\Android\Sdk\platform-tools\adb.exe`
2. **Android licences not accepted** (`flutter doctor` reports `X Android license
   status unknown`). Fix once:
   ```powershell
   flutter doctor --android-licenses
   ```
3. **No Visual Studio.** Flutter cannot build the Windows desktop shell. The CLI is a
   pure Dart program, so the host loop still works; for UI preview use Chrome
   (`flutter run -d chrome`) or the phone.
4. **Java 8 on PATH.** Never call bare `java` for Android work; Gradle uses the
   Flutter-configured JBR.

## 3. Install and check

```powershell
flutter doctor -v
cd D:\MAJANGA\krystal
dart pub get
dart analyze
```

## 4. Desktop loop

```powershell
# inspect without touching anything
dart run bin/krystal.dart inspect "C:\path\clip.mp4"

# decide and produce
dart run bin/krystal.dart make "C:\path\clip.mp4" --out "C:\path\out"

# machine-readable
dart run bin/krystal.dart make clip.mp4 --out out --json
```

Useful flags: `--fill fit|blur|pad|crop`, `--bitrate <kbps>`, `--single-pass`,
`--preset <x264>`, `--still-seconds <n>`, `--photo still|jpeg`.

## 5. Device loop

```powershell
$adb = "C:\Users\Sarafina001\AppData\Local\Android\Sdk\platform-tools\adb.exe"
$d   = "adb-38091JEHN08212-3AMy3s._adb-tls-connect._tcp"

& $adb -s $d shell getprop ro.product.model
& $adb -s $d push .\out\clip_krystal.mp4 /sdcard/Download/krystal/
& $adb -s $d shell content call --uri content://media --method scan_volume --arg external_primary
```

Then post from **WhatsApp Business** and pull the delivered copy:

```powershell
& $adb -s $d pull "/sdcard/Android/media/com.whatsapp.w4b/WhatsApp Business/Media/WhatsApp Business Video/Sent/VID-20261022-WA0025.mp4" .\returned\
```

Quirks that cost time before:

- `.\scripts\device.ps1` resolves the serial itself. The mDNS name is stable across
  reconnects; the `ip:port` behind it is not.
- `adb pull` paths with spaces must be passed unescaped, in quotes.
- `adb shell` mangles parentheses and quotes through PowerShell. Keep those commands
  simple, or use a pipe: `find ... | xargs rm -f`.
- `find -exec {} +` is unsupported on this device.
- Deleted files can linger in MediaStore and fail silently in the picker. Rescan after
  deleting.
- Status files expire in about 24 h. Compare by filename, never by count.

## 6. Build the APK

```powershell
cd D:\MAJANGA\krystal
flutter pub get
flutter analyze
flutter build apk --debug --target-platform android-arm64   # Pixel 7a
flutter install
```

`--target-platform android-arm64` skips the other three ABIs and turns a 312 MB
all-ABI debug APK into a much smaller one. Leave it out only when the APK must run on
emulators or x86 devices.

The app does the work in-process through FFmpegKit. The finished file lands in
`cacheDir/shared/` and is handed to the share sheet through the FileProvider declared
in `AndroidManifest.xml` (`${applicationId}.fileprovider`).

Android identity and versions:

| Setting | Value |
|---|---|
| Application id | `com.hanspxl.myshine` |
| minSdk | 24 |
| compileSdk / targetSdk | 36 / 36 |
| Java | 17 |
| NDK available | 28.2.13676358 |
| Gradle distribution | 9.3.1 |
| Encoder plugin | `ffmpeg_kit_flutter_new` 4.6.7 |

Measured on this machine:

- First debug build after a cold cache: **923 s** (~15 min).
- Output: `build/app/outputs/flutter-apk/app-debug.apk`, **312 MB** because it packs
  every ABI. `--split-per-abi` in release brings one ABI down to a normal size.
- A later release should switch to an FFmpegKit variant carrying only the codecs
  Krystal uses (x264, AAC, scale, signalstats).

## 7. Signing

- Now: debug signing, installed over ADB.
- Before any distribution: generate a release keystore, keep it outside the repo, and
  pass it through `key.properties` (which is gitignored).
- Never commit `*.jks`, `*.keystore`, `key.properties`, or `google-services.json`.

## 8. Repository rules

- `dart analyze` clean before committing code under `krystal/`.
- Media under `assets/samples`, `assets/out`, and large reference binaries are
  gitignored. They stay on disk.
- Commit messages follow Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:`).
