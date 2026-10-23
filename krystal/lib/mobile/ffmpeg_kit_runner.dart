/// FFmpegKit-backed runner for Android.
///
/// FFmpegKit runs ffmpeg in-process, so the core cannot spawn a binary. This
/// adapter feeds the same arguments to FFmpegKit and maps its return codes,
/// logs and statistics back onto [Ffmpeg].
library;

import 'dart:convert';

import 'package:ffmpeg_kit_flutter_new/ffmpeg_kit.dart';
import 'package:ffmpeg_kit_flutter_new/ffmpeg_kit_config.dart';
import 'package:ffmpeg_kit_flutter_new/ffprobe_kit.dart';
import 'package:ffmpeg_kit_flutter_new/return_code.dart';
import 'package:ffmpeg_kit_flutter_new/statistics.dart';

import '../src/ffmpeg.dart';

class FfmpegKitRunner implements Ffmpeg {
  FfmpegKitRunner();

  bool? _hasZscale;
  bool? _hasX264;

  @override
  Future<String> version() async {
    final out = await capture(['-hide_banner', '-version']);
    return out.split('\n').first;
  }

  @override
  Future<bool> get hasZscale async {
    if (_hasZscale != null) return _hasZscale!;
    final out = await capture(['-hide_banner', '-filters']);
    _hasZscale = out.contains('zscale');
    return _hasZscale!;
  }

  @override
  Future<bool> get hasX264 async {
    if (_hasX264 != null) return _hasX264!;
    final out = await capture(['-hide_banner', '-encoders']);
    _hasX264 = out.contains('libx264');
    return _hasX264!;
  }

  @override
  Future<ProbeData> probe(String path) async {
    final session = await FFprobeKit.executeWithArguments([
      '-v',
      'error',
      '-print_format',
      'json',
      '-show_format',
      '-show_streams',
      path,
    ]);
    final code = await session.getReturnCode();
    final out = await session.getOutput() ?? '';
    if (!ReturnCode.isSuccess(code)) {
      throw FfmpegException('ffprobe $path', code?.getValue() ?? -1, out);
    }
    return ProbeData(jsonDecode(out) as Map<String, dynamic>);
  }

  @override
  Future<String> capture(List<String> args) async {
    final session = await FFmpegKit.executeWithArguments(args);
    final code = await session.getReturnCode();
    final out = await session.getOutput() ?? '';
    if (!ReturnCode.isSuccess(code)) {
      throw FfmpegException('ffmpeg ${args.join(' ')}', code?.getValue() ?? -1, out);
    }
    return out;
  }

  @override
  Future<void> run(
    List<String> args, {
    double? totalSeconds,
    void Function(double progress, String speed)? onProgress,
    bool echo = false,
  }) async {
    final canReport = onProgress != null && totalSeconds != null && totalSeconds > 0;
    if (canReport) {
      FFmpegKitConfig.enableStatisticsCallback((Statistics stats) {
        final ms = stats.getTime();
        if (ms < 0) return;
        final p = (ms / 1000 / totalSeconds).clamp(0.0, 1.0);
        onProgress(p, '${stats.getSpeed().toStringAsFixed(2)}x');
      });
    }

    try {
      final session = await FFmpegKit.executeWithArguments(args);
      final code = await session.getReturnCode();
      if (!ReturnCode.isSuccess(code)) {
        final out = await session.getOutput() ?? '';
        throw FfmpegException(
          'ffmpeg ${args.join(' ')}',
          code?.getValue() ?? -1,
          out,
        );
      }
    } finally {
      if (canReport) FFmpegKitConfig.enableStatisticsCallback();
    }
  }

  @override
  void cancel() {
    FFmpegKit.cancel();
  }

  @override
  Future<List<double>> sceneCuts(String path, {double threshold = 0.28}) async {
    final text = await capture([
      '-hide_banner',
      '-loglevel',
      'info',
      '-i',
      path,
      '-filter:v',
      "select='gt(scene,$threshold)',metadata=print",
      '-an',
      '-f',
      'null',
      Ffmpeg.nullSink,
    ]);
    final cuts = <double>[];
    for (final line in const LineSplitter().convert(text)) {
      if (!line.contains('pts_time:')) continue;
      final m = RegExp(r'pts_time:([0-9.]+)').firstMatch(line);
      if (m != null) {
        final t = double.tryParse(m.group(1)!);
        if (t != null) cuts.add(t);
      }
    }
    cuts.sort();
    return cuts;
  }
}
