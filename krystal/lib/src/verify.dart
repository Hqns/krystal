/// Quality and compliance checks for produced files.
library;

import 'dart:convert';
import 'dart:io';

import 'ffmpeg.dart';
import 'models.dart';

class Verify {
  Verify(this.ffmpeg);
  final Ffmpeg ffmpeg;

  /// SSIM between the encoded file and the ideal filtered frames.
  ///
  /// The encoder's own filter graph is replayed against the source, so the
  /// score isolates compression loss rather than scaling or letterboxing.
  Future<double?> ssimVsGraph(
    String source,
    MediaInfo output,
    String graph,
  ) async {
    final ref = graph
        .replaceFirst('[0:v]', '[1:v]')
        .replaceFirst(RegExp(r'\[v\]$'), '[ref]');
    final args = [
      '-hide_banner',
      '-loglevel', 'info',
      '-i', output.path,
      '-i', source,
      '-filter_complex', '$ref;[0:v][ref]ssim',
      '-an',
      '-shortest',
      '-f', 'null',
      Ffmpeg.nullSink,
    ];
    final p = await Process.start(ffmpeg.ffmpegPath, args);
    final errFuture = p.stderr.transform(utf8.decoder).join();
    final outFuture = p.stdout.drain<void>();
    final code = await p.exitCode;
    final err = await errFuture;
    await outFuture;
    if (code != 0) return null;
    final m = RegExp(r'All:\s*([0-9.]+)').firstMatch(err);
    return m == null ? null : double.tryParse(m.group(1)!);
  }

  /// SSIM of [output] against [source], after fitting the source into the
  /// output's geometry. Returns null when the comparison is not meaningful.
  Future<double?> ssim(String source, MediaInfo output) async {
    final args = [
      '-hide_banner',
      '-loglevel', 'info',
      '-i', source,
      '-i', output.path,
      '-filter_complex',
      '[0:v]scale=${output.width}:${output.height}:'
          'force_original_aspect_ratio=decrease:flags=bicubic,'
          'pad=${output.width}:${output.height}:(ow-iw)/2:(oh-ih)/2,'
          'setsar=1,setpts=PTS-STARTPTS[a];'
          '[1:v]setsar=1,setpts=PTS-STARTPTS[b];'
          '[a][b]ssim',
      '-an',
      '-shortest',
      '-f', 'null',
      Ffmpeg.nullSink,
    ];
    final p = await Process.start(ffmpeg.ffmpegPath, args);
    final errFuture = p.stderr.transform(utf8.decoder).join();
    final outFuture = p.stdout.drain<void>();
    final code = await p.exitCode;
    final err = await errFuture;
    await outFuture;
    if (code != 0) return null;
    final m = RegExp(r'All:\s*([0-9.]+)').firstMatch(err);
    return m == null ? null : double.tryParse(m.group(1)!);
  }

  /// A one-line compliance verdict for a produced file.
  String verdict(MediaInfo info, StatusProfile profile) {
    final notes = <String>[];
    if (info.pixelFormat != 'yuv420p') notes.add('pixel format ${info.pixelFormat}');
    if (info.fps > profile.fps + 0.1) notes.add('fps ${info.fps.toStringAsFixed(1)}');
    if (info.bitrate > Gate.highestPass) {
      notes.add('over the gate at ${(info.bitrate / 1000).round()} kbps');
    }
    if (info.sizeBytes > Gate.maxBytes) notes.add('file too large');
    if (info.duration > Gate.maxDuration + 0.5) notes.add('too long');
    if (info.videoCodec != 'h264') notes.add('codec ${info.videoCodec}');
    return notes.isEmpty ? 'compliant' : notes.join(', ');
  }

  String asJson(MediaInfo info, StatusProfile profile, {double? ssim}) =>
      const JsonEncoder.withIndent('  ').convert({
        'path': info.path,
        'resolution': info.resolution,
        'fps': info.fps,
        'codec': info.videoCodec,
        'pixelFormat': info.pixelFormat,
        'bitrate': info.bitrate,
        'sizeBytes': info.sizeBytes,
        'duration': info.duration,
        'verdict': verdict(info, profile),
        if (ssim != null) 'ssim': ssim,
      });
}
