import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:path_provider/path_provider.dart';

import '../src/encode.dart';
import '../src/ffmpeg.dart';
import '../src/models.dart';
import 'ffmpeg_kit_runner.dart';

enum JobStage { idle, running, done, failed }

/// Owns one encode at a time: pick, plan, encode, hand over.
class KrystalJob extends ChangeNotifier {
  KrystalJob() : _ffmpeg = FfmpegKitRunner();

  final FfmpegKitRunner _ffmpeg;
  late final Encoder _encoder = Encoder(_ffmpeg);

  bool _disposed = false;
  int _run = 0;

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }

  void _publish() {
    if (!_disposed) notifyListeners();
  }

  JobStage stage = JobStage.idle;
  String? sourceName;
  EncodeResult? result;
  double progress = 0;
  String speed = '';
  String? error;

  bool get busy => stage == JobStage.running;

  Future<void> encode(String path) async {
    final run = ++_run;
    stage = JobStage.running;
    sourceName = path.split(RegExp(r'[\\/]')).last;
    progress = 0;
    speed = '';
    error = null;
    result = null;
    _publish();

    try {
      final tmp = await getTemporaryDirectory();
      final outDir = Directory('${tmp.path}/shared');
      await outDir.create(recursive: true);

      final encoded = await _encoder.encode(
        path,
        StatusProfile.measured,
        outputDir: outDir.path,
        onProgress: (p, s) {
          if (run != _run) return;
          progress = p;
          speed = s;
          _publish();
        },
      );

      if (run != _run) return;
      result = encoded;
      progress = 1;
      stage = JobStage.done;
    } on FfmpegException catch (e) {
      if (run != _run) return;
      error = e.stderr.isNotEmpty ? e.stderr : e.toString();
      stage = JobStage.failed;
    } catch (e) {
      if (run != _run) return;
      error = e.toString();
      stage = JobStage.failed;
    }
    if (run != _run) return;
    _publish();
  }

  /// Stops the running encode. The abandoned future is ignored.
  void cancel() {
    if (stage != JobStage.running) return;
    _run++;
    _ffmpeg.cancel();
    _clear();
    _publish();
  }

  void reset() {
    _run++;
    _clear();
    _publish();
  }

  void _clear() {
    stage = JobStage.idle;
    sourceName = null;
    result = null;
    progress = 0;
    speed = '';
    error = null;
  }
}
