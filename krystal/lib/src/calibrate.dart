/// The measurement loop: a known chart goes out, the returned file tells us
/// what the device's WhatsApp actually did.
library;

import 'dart:convert';
import 'dart:io';

import 'ffmpeg.dart';
import 'models.dart';
import 'probe.dart';
import 'verify.dart';

class CalibrationReport {
  CalibrationReport({
    required this.chart,
    required this.returned,
    required this.resolutionPreserved,
    required this.bitrateRatio,
    required this.verdicts,
    this.ssim,
  });

  final MediaInfo chart;
  final MediaInfo returned;
  final bool resolutionPreserved;
  final double bitrateRatio;
  final List<String> verdicts;
  final double? ssim;

  bool get passedThrough => resolutionPreserved && bitrateRatio > 0.85;

  Map<String, Object?> toJson() => {
        'chart': {
          'resolution': chart.resolution,
          'bitrate': chart.bitrate,
          'fps': chart.fps,
          'sizeBytes': chart.sizeBytes,
        },
        'returned': {
          'resolution': returned.resolution,
          'bitrate': returned.bitrate,
          'fps': returned.fps,
          'pixelFormat': returned.pixelFormat,
          'sizeBytes': returned.sizeBytes,
        },
        'resolutionPreserved': resolutionPreserved,
        'bitrateRatio': bitrateRatio,
        'ssim': ssim,
        'passedThrough': passedThrough,
        'verdicts': verdicts,
      };
}

class Calibrator {
  Calibrator(this.ffmpeg)
      : _probe = Probe(ffmpeg),
        _verify = Verify(ffmpeg);

  final Ffmpeg ffmpeg;
  final Probe _probe;
  final Verify _verify;

  /// Writes a test chart: fine grid, colour pattern, moving element, 1 kHz tone.
  Future<String> writeChart(
    String output, {
    int width = 2160,
    int height = 3840,
    double seconds = 4,
  }) async {
    final args = <String>[
      '-y', '-hide_banner', '-loglevel', 'error',
      '-f', 'lavfi',
      '-i', 'testsrc2=size=${width}x$height:rate=30:duration=$seconds',
      '-f', 'lavfi',
      '-i', 'sine=frequency=1000:sample_rate=48000:duration=$seconds',
      '-vf', 'drawgrid=w=iw/16:h=ih/16:t=2:c=white@0.3,format=yuv420p',
      '-c:v', 'libx264',
      '-preset', 'veryfast',
      '-crf', '18',
      '-profile:v', 'high',
      '-level', '5.1',
      '-pix_fmt', 'yuv420p',
      '-g', '60',
      '-c:a', 'aac',
      '-b:a', '128k',
      '-shortest',
      '-movflags', '+faststart',
      output,
    ];
    await ffmpeg.run(args, totalSeconds: seconds);
    return output;
  }

  Future<CalibrationReport> analyze({
    required String chartPath,
    required String returnedPath,
  }) async {
    final chart = await _probe.inspect(chartPath);
    final returned = await _probe.inspect(returnedPath);

    final resolutionPreserved =
        chart.width == returned.width && chart.height == returned.height;
    final bitrateRatio =
        chart.bitrate == 0 ? 0.0 : returned.bitrate / chart.bitrate;

    final verdicts = <String>[];
    if (resolutionPreserved) {
      verdicts.add('Resolution survived: ${returned.resolution}.');
    } else {
      verdicts.add(
        'Downscaled by WhatsApp: ${chart.resolution} → ${returned.resolution}.',
      );
    }
    if (bitrateRatio > 0.85) {
      verdicts.add('Bitrate preserved (${(bitrateRatio * 100).round()}% of source): '
          'pass-through is likely.');
    } else if (bitrateRatio > 0.4) {
      verdicts.add('Re-encoded at ${(bitrateRatio * 100).round()}% of the source bitrate.');
    } else {
      verdicts.add('Heavily re-encoded: ${(bitrateRatio * 100).round()}% of the source bitrate.');
    }
    if ((returned.fps - chart.fps).abs() > 0.5) {
      verdicts.add('Frame rate changed: ${chart.fps.toStringAsFixed(1)} → '
          '${returned.fps.toStringAsFixed(1)} fps.');
    }
    if (returned.pixelFormat != chart.pixelFormat) {
      verdicts.add('Pixel format changed: ${chart.pixelFormat} → ${returned.pixelFormat}.');
    }

    final ssim = await _verify.ssim(chartPath, returned);
    if (ssim != null) {
      verdicts.add('SSIM ${ssim.toStringAsFixed(4)} '
          '(${ssim > 0.98 ? 'visually intact' : ssim > 0.95 ? 'mild loss' : 'visible loss'}).');
    }

    return CalibrationReport(
      chart: chart,
      returned: returned,
      resolutionPreserved: resolutionPreserved,
      bitrateRatio: bitrateRatio,
      verdicts: verdicts,
      ssim: ssim,
    );
  }

  /// Writes a profile tuned to the measured ceilings.
  Future<String> writeDeviceProfile(
    CalibrationReport report,
    String path,
  ) async {
    final observed = (report.returned.bitrate * 1.02).floor();
    final measured = StatusProfile.measured.copyWith(
      maxBitrate: observed.clamp(300000, Gate.totalBitrate),
    );
    await File(path).writeAsString(
      const JsonEncoder.withIndent('  ').convert({
        'measuredAt': DateTime.now().toIso8601String(),
        'profile': measured.toJson(),
        'report': report.toJson(),
      }),
    );
    return path;
  }
}
