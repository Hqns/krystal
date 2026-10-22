/// Converts ffprobe output into [MediaInfo].
library;

import 'dart:io';

import 'ffmpeg.dart';
import 'models.dart';

const _imageExtensions = {
  '.jpg', '.jpeg', '.png', '.webp', '.bmp', '.tif', '.tiff', '.heic', '.heif', '.avif',
};

class Probe {
  Probe(this.ffmpeg);
  final Ffmpeg ffmpeg;

  Future<MediaInfo> inspect(String path) async {
    final file = File(path);
    if (!await file.exists()) {
      throw ArgumentError('Input not found: $path');
    }
    final data = await ffmpeg.probe(path);
    final v = data.videoStream;
    if (v == null) {
      throw ArgumentError('No video stream in $path');
    }
    final a = data.audioStream;
    final format = data.format;

    final ext = path.toLowerCase();
    final dot = ext.lastIndexOf('.');
    final extension = dot >= 0 ? ext.substring(dot) : '';

    final width = _int(v['width']);
    final height = _int(v['height']);
    final duration = _double(format['duration']) ??
        _double(v['duration']) ??
        (durationFromFrameCount(v) ?? 0);

    final isImage = _imageExtensions.contains(extension) ||
        (duration == 0 && a == null && _int(v['nb_frames']) <= 1);

    final transfer = (v['color_transfer'] as String?) ?? 'unknown';
    final primaries = (v['color_primaries'] as String?) ?? 'unknown';

    return MediaInfo(
      path: path,
      kind: isImage ? SourceKind.image : SourceKind.video,
      width: width,
      height: height,
      duration: isImage ? 0 : duration,
      fps: _fps(v),
      bitrate: _int(format['bit_rate']),
      sizeBytes: _int(format['size']),
      videoCodec: (v['codec_name'] as String?) ?? 'unknown',
      audioCodec: (a?['codec_name'] as String?) ?? 'none',
      pixelFormat: (v['pix_fmt'] as String?) ?? 'unknown',
      colorTransfer: transfer,
      colorPrimaries: primaries,
      hasAudio: a != null,
      audioChannels: _int(a?['channels']),
      audioSampleRate: _int(a?['sample_rate']),
      rotation: _rotation(v),
    );
  }

  static double? durationFromFrameCount(Map<String, dynamic> v) {
    final frames = int.tryParse('${v['nb_frames'] ?? ''}');
    final rate = _parseRate(v['avg_frame_rate']) ?? _parseRate(v['r_frame_rate']);
    if (frames == null || rate == null || rate == 0) return null;
    return frames / rate;
  }

  static int _rotation(Map<String, dynamic> v) {
    final side = v['side_data_list'];
    if (side is List) {
      for (final entry in side) {
        if (entry is Map && entry['rotation'] != null) {
          return (entry['rotation'] as num).round();
        }
      }
    }
    final tags = v['tags'];
    if (tags is Map && tags['rotate'] != null) {
      return int.tryParse('${tags['rotate']}') ?? 0;
    }
    return 0;
  }

  static double _fps(Map<String, dynamic> v) {
    return _parseRate(v['avg_frame_rate']) ??
        _parseRate(v['r_frame_rate']) ??
        30;
  }

  static double? _parseRate(Object? raw) {
    if (raw == null) return null;
    final s = '$raw';
    if (s == '0/0') return null;
    final parts = s.split('/');
    if (parts.length == 2) {
      final n = double.tryParse(parts[0]);
      final d = double.tryParse(parts[1]);
      if (n == null || d == null || d == 0) return null;
      return n / d;
    }
    return double.tryParse(s);
  }

  static int _int(Object? v) => int.tryParse('${v ?? ''}') ?? 0;
  static double? _double(Object? v) => double.tryParse('${v ?? ''}');
}
