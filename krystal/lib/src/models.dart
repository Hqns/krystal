/// Core data model for the Krystal encoder.
library;

enum SourceKind { image, video }

/// Everything the planner needs to know about an input file.
class MediaInfo {
  final String path;
  final SourceKind kind;
  final int width;
  final int height;
  final double duration;
  final double fps;
  final int bitrate;
  final int sizeBytes;
  final String videoCodec;
  final String audioCodec;
  final String pixelFormat;
  final String colorTransfer;
  final String colorPrimaries;
  final bool hasAudio;
  final int audioChannels;
  final int audioSampleRate;
  final int rotation;

  const MediaInfo({
    required this.path,
    required this.kind,
    required this.width,
    required this.height,
    required this.duration,
    required this.fps,
    required this.bitrate,
    required this.sizeBytes,
    required this.videoCodec,
    required this.audioCodec,
    required this.pixelFormat,
    required this.colorTransfer,
    required this.colorPrimaries,
    required this.hasAudio,
    required this.audioChannels,
    required this.audioSampleRate,
    required this.rotation,
  });

  /// Placeholder used before the first probe completes.
  const MediaInfo.empty()
      : path = '',
        kind = SourceKind.video,
        width = 0,
        height = 0,
        duration = 0,
        fps = 0,
        bitrate = 0,
        sizeBytes = 0,
        videoCodec = '',
        audioCodec = '',
        pixelFormat = '',
        colorTransfer = '',
        colorPrimaries = '',
        hasAudio = false,
        audioChannels = 0,
        audioSampleRate = 0,
        rotation = 0;

  /// Rotation normalised to 0, 90, 180 or 270 degrees. FFmpeg reports
  /// anticlockwise turns as negative values, so -90 is a quarter turn too.
  int get normalizedRotation {
    final r = rotation % 360;
    return r < 0 ? r + 360 : r;
  }

  bool get isQuarterTurn =>
      normalizedRotation == 90 || normalizedRotation == 270;

  /// Dimensions as the viewer sees them, with the display matrix applied.
  int get displayWidth => isQuarterTurn ? height : width;
  int get displayHeight => isQuarterTurn ? width : height;

  bool get isPortrait => displayHeight >= displayWidth;
  double get aspect => displayWidth / displayHeight;

  /// PQ or HLG transfer, or a high-bit-depth format.
  bool get isHdr {
    const transfers = {'smpte2084', 'arib-std-b67'};
    if (transfers.contains(colorTransfer)) return true;
    return pixelFormat.contains('10le') ||
        pixelFormat.contains('12le') ||
        pixelFormat.contains('p010') ||
        pixelFormat.contains('p216');
  }

  /// True when a 10-bit / 4:2:2 / 4:4:4 source has to be flattened for Android.
  bool get needs8Bit => pixelFormat != 'yuv420p' && pixelFormat != 'yuvj420p';

  String get resolution => '${displayWidth}x$displayHeight';

  @override
  String toString() =>
      '$resolution ${fps.toStringAsFixed(2)}fps $videoCodec/$pixelFormat '
      '${(bitrate / 1000000).toStringAsFixed(2)}Mbps '
      '${duration.toStringAsFixed(2)}s';
}

/// The measured delivery gate.
///
/// Measured on the Pixel 7a against WhatsApp 2.26.40.76 by posting from
/// WhatsApp Business and reading the delivered file back out of
/// `.../WhatsApp Business Video/Sent/`. Pass-through was proved by comparing
/// H.264 elementary-stream MD5s, not inferred from how the status looked.
///
/// Passes, total kbps: 534, 878, 1295, 1408, 1635, 1658, 1684, 1718, 1737, 1785.
/// Failures, total kbps: 1836, 1861, 1897, 1911, 1934.
///
/// Nothing else gates. 2160x3840 passed at 1408 kbps, 30 s passed at 1658 kbps,
/// and a 5.93 MB file passed while a 1.41 MB file failed.
abstract final class Gate {
  /// Highest total bitrate ever observed to arrive untouched.
  static const highestPass = 1785000;

  /// Lowest total bitrate ever observed to be re-encoded to 720x1280.
  static const lowestFailure = 1836000;

  /// Working target. 65 kbps of clearance below [highestPass].
  static const totalBitrate = 1720000;

  static const audioBitrate = 96000;

  /// Video share of [totalBitrate] when an audio track is present.
  static const videoBitrate = totalBitrate - audioBitrate;

  /// Files at or below this are handed over untouched. Deliberately under
  /// [highestPass]: the wall lives somewhere inside the 1785-1836 window.
  static const passThroughCeiling = 1750000;

  static const maxDuration = 60.0;
  static const maxBytes = 16000000;

  static bool passesThrough(int bitrate) =>
      bitrate > 0 && bitrate <= passThroughCeiling;
}

/// How much the picture moves, which decides how many pixels 1.72 Mbps can
/// actually carry.
enum MotionClass {
  still(3840, 'still'),
  nearStatic(2560, 'near-static'),
  light(1920, 'light motion'),
  general(1280, 'general motion'),
  heavy(960, 'heavy motion');

  const MotionClass(this.longEdge, this.label);

  /// Long edge to encode at, in pixels.
  final int longEdge;
  final String label;

  /// Thresholds are engineering defaults for x264 at 1.72 Mbps, not
  /// measurements of WhatsApp. The on-device comparison refines them against
  /// real content and can replace them per device.
  static MotionClass fromScore(double motion) {
    if (motion < 1.0) return still;
    if (motion < 4.0) return nearStatic;
    if (motion < 10.0) return light;
    if (motion < 24.0) return general;
    return heavy;
  }
}

/// A target specification for WhatsApp status media.
class StatusProfile {
  final String name;
  final int fps;

  /// Total bitrate, audio included.
  final int maxBitrate;
  final int audioBitrate;
  final int maxBytes;
  final double maxSegment;
  final String preset;
  final int crf;
  final String h264Profile;
  final String h264Level;

  const StatusProfile({
    required this.name,
    required this.fps,
    required this.maxBitrate,
    required this.audioBitrate,
    required this.maxBytes,
    required this.maxSegment,
    this.preset = 'veryfast',
    this.crf = 19,
    this.h264Profile = 'high',
    this.h264Level = '5.1',
  });

  int get gop => fps * 2;

  StatusProfile copyWith({
    String? name,
    int? fps,
    int? maxBitrate,
    int? audioBitrate,
    int? maxBytes,
    double? maxSegment,
    String? preset,
    int? crf,
    String? h264Profile,
    String? h264Level,
  }) =>
      StatusProfile(
        name: name ?? this.name,
        fps: fps ?? this.fps,
        maxBitrate: maxBitrate ?? this.maxBitrate,
        audioBitrate: audioBitrate ?? this.audioBitrate,
        maxBytes: maxBytes ?? this.maxBytes,
        maxSegment: maxSegment ?? this.maxSegment,
        preset: preset ?? this.preset,
        crf: crf ?? this.crf,
        h264Profile: h264Profile ?? this.h264Profile,
        h264Level: h264Level ?? this.h264Level,
      );

  Map<String, Object?> toJson() => {
        'name': name,
        'fps': fps,
        'maxBitrate': maxBitrate,
        'audioBitrate': audioBitrate,
        'maxBytes': maxBytes,
        'maxSegment': maxSegment,
        'preset': preset,
        'crf': crf,
        'h264Profile': h264Profile,
        'h264Level': h264Level,
      };

  /// The measured envelope. This is the only profile that describes reality.
  static const measured = StatusProfile(
    name: 'measured',
    fps: 30,
    maxBitrate: Gate.totalBitrate,
    audioBitrate: Gate.audioBitrate,
    maxBytes: Gate.maxBytes,
    maxSegment: Gate.maxDuration,
  );

  /// Same gate, cheaper encoder settings for slow devices.
  static const compat = StatusProfile(
    name: 'compat',
    fps: 30,
    maxBitrate: Gate.totalBitrate,
    audioBitrate: 64000,
    maxBytes: Gate.maxBytes,
    maxSegment: Gate.maxDuration,
    preset: 'ultrafast',
    h264Level: '4.2',
  );

  static StatusProfile byName(String name) => switch (name) {
        'compat' => compat,
        _ => measured,
      };
}

/// One output file to produce.
class SegmentPlan {
  final int index;
  final double start;
  final double duration;

  const SegmentPlan({
    required this.index,
    required this.start,
    required this.duration,
  });

  double get end => start + duration;
}

enum PlanKind {
  /// Hand the file over untouched. Not one byte re-encoded.
  passThrough,

  /// Re-encode under the gate at the resolution the content can carry.
  encode,
}

/// The complete decision for one input.
class EncodePlan {
  final MediaInfo info;
  final StatusProfile profile;
  final PlanKind kind;
  final List<SegmentPlan> segments;
  final int targetWidth;
  final int targetHeight;
  final int videoBitrate;
  final String fill;
  final MotionClass motion;

  const EncodePlan({
    required this.info,
    required this.profile,
    required this.kind,
    required this.segments,
    required this.targetWidth,
    required this.targetHeight,
    required this.videoBitrate,
    required this.fill,
    required this.motion,
  });

  bool get isPassThrough => kind == PlanKind.passThrough;
  bool get isSplit => segments.length > 1;

  /// Why this plan was chosen, in one line, for the quality report.
  String get rationale => isPassThrough
      ? 'Already under the gate at ${(info.bitrate / 1000).round()} kbps, '
          'handed over untouched.'
      : '${motion.label} at ${targetWidth}x$targetHeight, '
          '${(videoBitrate / 1000).round()} kbps video.';
}

class EncodeResult {
  final List<String> outputs;
  final List<MediaInfo> outputsInfo;
  final List<String> warnings;

  /// Filter graph used to produce the outputs. Lets the verifier compare the
  /// encoded file against the ideal filtered frames instead of the raw source.
  final String? referenceGraph;

  const EncodeResult(
    this.outputs,
    this.outputsInfo,
    this.warnings, {
    this.referenceGraph,
  });
}
