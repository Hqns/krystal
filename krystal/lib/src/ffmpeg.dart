/// Runs ffmpeg and ffprobe.
///
/// Desktop uses a child process; Android uses FFmpegKit, which runs in-process
/// and reports progress through a statistics callback. Both implement the same
/// surface, so the planner, filter builders, encoder and verifier stay shared.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

class FfmpegException implements Exception {
  FfmpegException(this.command, this.exitCode, this.stderr);

  final String command;
  final int exitCode;
  final String stderr;

  @override
  String toString() {
    final tail = stderr.length > 4000 ? stderr.substring(stderr.length - 4000) : stderr;
    return 'ffmpeg failed ($exitCode)\n$command\n$tail';
  }
}

class ProbeData {
  ProbeData(this.json);
  final Map<String, dynamic> json;

  Map<String, dynamic>? get videoStream {
    final streams = (json['streams'] as List?)?.cast<Map<String, dynamic>>() ?? [];
    for (final s in streams) {
      if (s['codec_type'] == 'video') return s;
    }
    return null;
  }

  Map<String, dynamic>? get audioStream {
    final streams = (json['streams'] as List?)?.cast<Map<String, dynamic>>() ?? [];
    for (final s in streams) {
      if (s['codec_type'] == 'audio') return s;
    }
    return null;
  }

  Map<String, dynamic> get format =>
      (json['format'] as Map<String, dynamic>?) ?? const {};
}

abstract class Ffmpeg {
  static String get nullSink => Platform.isWindows ? 'NUL' : '/dev/null';

  Future<String> version();

  Future<bool> get hasZscale;
  Future<bool> get hasX264;

  Future<ProbeData> probe(String path);

  /// Runs ffmpeg and returns its combined log. Filters and encoders write to
  /// either stream, and the callers parse both.
  Future<String> capture(List<String> args);

  /// Runs ffmpeg, reporting progress in the 0..1 range when [totalSeconds] is
  /// known.
  Future<void> run(
    List<String> args, {
    double? totalSeconds,
    void Function(double progress, String speed)? onProgress,
    bool echo = false,
  });

  /// Returns the scene-change timestamps of a video, in seconds.
  Future<List<double>> sceneCuts(String path, {double threshold = 0.28});

  /// Stops the running command. The pending future throws.
  void cancel();
}

class DesktopFfmpeg implements Ffmpeg {
  DesktopFfmpeg({String? ffmpegPath, String? ffprobePath})
      : ffmpegPath = ffmpegPath ?? Platform.environment['FFMPEG'] ?? 'ffmpeg',
        ffprobePath = ffprobePath ?? Platform.environment['FFPROBE'] ?? 'ffprobe';

  final String ffmpegPath;
  final String ffprobePath;

  bool? _hasZscale;
  bool? _hasX264;
  Process? _active;

  @override
  void cancel() => _active?.kill();

  @override
  Future<String> version() async {
    final r = await _capture(ffmpegPath, ['-hide_banner', '-version']);
    return r.split('\n').first;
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
    final r = await _capture(ffprobePath, [
      '-v',
      'error',
      '-print_format',
      'json',
      '-show_format',
      '-show_streams',
      path,
    ]);
    return ProbeData(jsonDecode(r) as Map<String, dynamic>);
  }

  @override
  Future<String> capture(List<String> args) async {
    final p = await Process.start(ffmpegPath, args, runInShell: false);
    _active = p;
    final out = p.stdout.transform(utf8.decoder).join();
    final err = p.stderr.transform(utf8.decoder).join();
    final code = await p.exitCode;
    _active = null;
    final stdout = await out;
    final stderr = await err;
    if (code != 0) {
      throw FfmpegException('ffmpeg ${args.join(' ')}', code, stderr);
    }
    return '$stdout\n$stderr';
  }

  Future<String> _capture(String bin, List<String> args) async {
    final p = await Process.start(bin, args, runInShell: false);
    final out = p.stdout.transform(utf8.decoder).join();
    final err = p.stderr.transform(utf8.decoder).join();
    final code = await p.exitCode;
    final stdout = await out;
    final stderr = await err;
    if (code != 0) {
      throw FfmpegException('$bin ${args.join(' ')}', code, stderr);
    }
    return stdout;
  }

  @override
  Future<void> run(
    List<String> args, {
    double? totalSeconds,
    void Function(double progress, String speed)? onProgress,
    bool echo = false,
  }) async {
    final command = '$ffmpegPath ${args.join(' ')}';
    if (echo) stderr.writeln('> $command');

    final p = await Process.start(ffmpegPath, args, runInShell: false);
    _active = p;
    final errBuffer = StringBuffer();

    final stderrDone = p.stderr.transform(utf8.decoder).listen((chunk) {
      errBuffer.write(chunk);
    }).asFuture<void>();

    var lastSpeed = '';
    final stdoutDone = p.stdout
        .transform(utf8.decoder)
        .transform(const LineSplitter())
        .listen((line) {
      if (!line.contains('=')) return;
      final i = line.indexOf('=');
      final key = line.substring(0, i);
      final value = line.substring(i + 1).trim();
      if (key == 'speed') {
        lastSpeed = value;
        return;
      }
      if (key == 'out_time_us' || key == 'out_time_ms') {
        final us = int.tryParse(value);
        if (us == null || totalSeconds == null || totalSeconds <= 0) return;
        onProgress?.call((us / 1e6 / totalSeconds).clamp(0.0, 1.0), lastSpeed);
      }
    }).asFuture<void>();

    final code = await p.exitCode;
    _active = null;
    await Future.wait([stderrDone, stdoutDone]);

    if (code != 0) {
      throw FfmpegException(command, code, errBuffer.toString());
    }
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
