/// Measures how much a clip moves.
///
/// The gate is a fixed bitrate, so the only freedom left is how many pixels to
/// spend it on. That choice is entirely about motion: a photograph can hold 4K
/// at 1.7 Mbps, a crowd scene cannot hold 1080p.
library;

import 'dart:convert';
import 'dart:io';

import 'ffmpeg.dart';

class MotionAnalyzer {
  const MotionAnalyzer(this.ffmpeg);

  final Ffmpeg ffmpeg;

  /// Mean absolute luma difference between consecutive frames, averaged over a
  /// 256x256 downscale sampled at 10 fps. A still clip scores 0.
  Future<double> score(String path) async {
    final args = [
      '-hide_banner',
      '-nostdin',
      '-i', path,
      '-t', '60',
      '-an',
      '-filter:v',
      'fps=10,scale=256:256:flags=fast_bilinear,'
          'tblend=all_mode=difference,signalstats,'
          'metadata=print:key=lavfi.signalstats.YAVG',
      '-f', 'null',
      Ffmpeg.nullSink,
    ];

    final p = await Process.start(ffmpeg.ffmpegPath, args, runInShell: false);
    final errFuture = p.stderr.transform(utf8.decoder).join();
    final outFuture = p.stdout.drain<void>();
    final code = await p.exitCode;
    final err = await errFuture;
    await outFuture;

    if (code != 0) {
      throw FfmpegException('ffmpeg -i $path (motion)', code, err);
    }

    const marker = 'lavfi.signalstats.YAVG=';
    final values = <double>[];
    for (final line in const LineSplitter().convert(err)) {
      final i = line.indexOf(marker);
      if (i < 0) continue;
      final v = double.tryParse(line.substring(i + marker.length).trim());
      if (v != null && v.isFinite) values.add(v);
    }

    if (values.length < 2) return 0;

    // Frame one is a difference against nothing and is always large.
    final usable = values.sublist(1)..sort();
    // Trim the top 5 percent so one cut does not classify the whole clip.
    final keep = (usable.length * 0.95).ceil().clamp(1, usable.length);
    final trimmed = usable.sublist(0, keep);
    return trimmed.reduce((a, b) => a + b) / trimmed.length;
  }
}
