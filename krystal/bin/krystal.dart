import 'dart:convert';
import 'dart:io';

import 'package:krystal/krystal.dart';

const _usage = '''
Krystal — WhatsApp Status without the blur.

  krystal inspect <file...>
  krystal motion <file...>
  krystal make <file...> [options]
  krystal chart [--out calibration.mp4] [--size 2160x3840]
  krystal check --chart <original> --returned <file> [--write-profile device.json]

make options:
  --profile measured|compat            default: measured
  --fill fit|pad|crop|blur             default: fit
  --out <dir>                          default: next to the input
  --bitrate <kbps>                     override the video bitrate
  --segment <seconds>                  override the segment length
  --preset <x264 preset>               default: from profile
  --single-pass                        CRF instead of two-pass ABR
  --crf <n>                            only with --single-pass
  --sharpen                            off by default
  --no-tonemap
  --photo still|jpeg                   default: still
  --still-seconds <n>                  default: 4
  --json                               machine-readable output
''';

Future<void> main(List<String> argv) async {
  if (argv.isEmpty || argv.first == '--help' || argv.first == '-h') {
    stdout.writeln(_usage);
    return;
  }

  final command = argv.first;
  final rest = argv.sublist(1);
  final parsed = _parse(rest);

  final ffmpeg = DesktopFfmpeg();
  try {
    switch (command) {
      case 'inspect':
        await _inspect(ffmpeg, parsed);
      case 'motion':
        await _motion(ffmpeg, parsed);
      case 'make':
        await _make(ffmpeg, parsed);
      case 'chart':
        await _chart(ffmpeg, parsed);
      case 'check':
        await _check(ffmpeg, parsed);
      default:
        stderr.writeln('Unknown command: $command\n');
        stdout.writeln(_usage);
        exitCode = 2;
    }
  } on FfmpegException catch (e) {
    stderr.writeln(e.toString());
    exitCode = 1;
  } on ArgumentError catch (e) {
    stderr.writeln(e.message);
    exitCode = 1;
  }
}

Future<void> _inspect(Ffmpeg ffmpeg, _Args args) async {
  final probe = Probe(ffmpeg);
  for (final input in args.positional) {
    final info = await probe.inspect(input);
    stdout.writeln(info.path);
    stdout.writeln('  ${info.kind.name}  ${info.resolution}  '
        '${info.fps.toStringAsFixed(2)} fps  '
        '${(info.bitrate / 1e6).toStringAsFixed(2)} Mbps  '
        '${_mb(info.sizeBytes)} MB  ${_clock(info.duration)}');
    stdout.writeln('  codec ${info.videoCodec} / ${info.pixelFormat}'
        '${info.hasAudio ? '  audio ${info.audioCodec} ${info.audioChannels}ch' : '  no audio'}'
        '${info.isHdr ? '  HDR' : ''}'
        '${info.rotation != 0 ? '  rotation ${info.rotation}°' : ''}');
  }
}

Future<void> _motion(Ffmpeg ffmpeg, _Args args) async {
  if (args.positional.isEmpty) {
    stderr.writeln('motion needs at least one input file.');
    exitCode = 2;
    return;
  }

  final probe = Probe(ffmpeg);
  final analyzer = MotionAnalyzer(ffmpeg);

  for (final input in args.positional) {
    final info = await probe.inspect(input);
    final score = info.kind == SourceKind.image ? 0.0 : await analyzer.score(input);
    final cls = MotionClass.fromScore(score);

    // Never upscale: the ladder caps the long edge, it does not raise it.
    final sourceLong =
        info.displayWidth > info.displayHeight ? info.displayWidth : info.displayHeight;
    final longEdge = cls.longEdge < sourceLong ? cls.longEdge : sourceLong;
    final scale = longEdge / sourceLong;
    var w = (info.displayWidth * scale).round();
    var h = (info.displayHeight * scale).round();
    if (w.isOdd) w -= 1;
    if (h.isOdd) h -= 1;

    final name = input.split(RegExp(r'[\\/]')).last;
    stdout.writeln(name);
    stdout.writeln('  ${info.resolution}  ${_clock(info.duration)}  '
        '${(info.bitrate / 1e6).toStringAsFixed(2)} Mbps  ${_mb(info.sizeBytes)} MB');
    stdout.writeln('  motion ${score.toStringAsFixed(2)}  ->  ${cls.label}'
        '  ->  ${w}x$h');
  }
}

Future<void> _make(Ffmpeg ffmpeg, _Args args) async {
  if (args.positional.isEmpty) {
    stderr.writeln('make needs at least one input file.');
    exitCode = 2;
    return;
  }

  var profile = StatusProfile.byName(args.string('profile', 'balanced'));
  final sizeMb = args.number('size-mb');
  final bitrateKbps = args.number('bitrate');
  if (sizeMb != null) {
    profile = profile.copyWith(maxBytes: (sizeMb * 1000000).round());
  }
  if (bitrateKbps != null) {
    profile = profile.copyWith(maxBitrate: (bitrateKbps * 1000).round());
  }

  final photoMode = args.string('photo', 'still');
  final options = EncodeOptions(
    fill: args.string('fill', 'fit'),
    sharpen: args.flag('sharpen'),
    toneMapHdr: !args.flag('no-tonemap'),
    twoPass: !args.flag('single-pass'),
    still: photoMode == 'still',
    jpegPhoto: photoMode == 'jpeg',
    stillSeconds: args.number('still-seconds') ?? 4,
    bitrateOverride: bitrateKbps == null ? null : (bitrateKbps * 1000).round(),
    segmentSeconds: args.number('segment'),
    presetOverride: args.optional('preset'),
    crfOverride: args.number('crf')?.round(),
  );

  final encoder = Encoder(ffmpeg);
  final verify = Verify(ffmpeg);
  final results = [];
  final interactive = stdout.hasTerminal;

  for (final input in args.positional) {
    stdout.writeln('Encoding ${input.split(RegExp(r'[\\/]')).last}…');
    var lastPercent = -1;
    final result = await encoder.encode(
      input,
      profile,
      options: options,
      outputDir: args.optional('out'),
      onProgress: (p, speed) {
        if (!interactive) return;
        final percent = (p * 100).floor();
        if (percent == lastPercent) return;
        lastPercent = percent;
        final suffix = speed.isEmpty || speed == 'N/A' ? '' : '  $speed';
        stdout.write('\r  $percent%$suffix        ');
      },
    );
    if (interactive) stdout.write('\r');
    results.add(result);

    for (var i = 0; i < result.outputs.length; i++) {
      final info = result.outputsInfo[i];
      final ssim = (args.flag('json') || result.referenceGraph == null)
          ? null
          : await verify.ssimVsGraph(input, info, result.referenceGraph!);
      final line = '  ${result.outputs[i]}  ${info.resolution}  '
          '${info.fps.toStringAsFixed(0)}fps  '
          '${(info.bitrate / 1e6).toStringAsFixed(2)} Mbps  '
          '${_mb(info.sizeBytes)} MB  '
          '${ssim == null ? '' : 'SSIM ${ssim.toStringAsFixed(4)}  '}'
          '${verify.verdict(info, profile)}';
      stdout.writeln(line);
    }
    for (final warning in result.warnings) {
      stdout.writeln('  ! $warning');
    }
  }

  if (args.flag('json')) {
    final payload = results
        .expand((r) => r.outputsInfo)
        .map((i) => jsonDecode(verify.asJson(i, profile)))
        .toList();
    stdout.writeln(const JsonEncoder.withIndent('  ').convert(payload));
  }
}

Future<void> _chart(Ffmpeg ffmpeg, _Args args) async {
  final out = args.string('out', 'krystal_calibration.mp4');
  final size = args.string('size', '2160x3840');
  final parts = size.split('x');
  final w = int.tryParse(parts.first) ?? 2160;
  final h = int.tryParse(parts.length > 1 ? parts[1] : '3840') ?? 3840;

  final calibrator = Calibrator(ffmpeg);
  await calibrator.writeChart(out, width: w, height: h);
  final info = await Probe(ffmpeg).inspect(out);
  stdout.writeln('Chart written: $out  ${info.resolution}  '
      '${_mb(info.sizeBytes)} MB  ${_clock(info.duration)}');
  stdout.writeln('Post it to your status (audience: one trusted contact), '
      'save it from the other device, then run:');
  stdout.writeln('  krystal check --chart $out --returned <saved file>');
}

Future<void> _check(Ffmpeg ffmpeg, _Args args) async {
  final chart = args.optional('chart');
  final returned = args.optional('returned');
  if (chart == null || returned == null) {
    stderr.writeln('check needs --chart <original> and --returned <saved file>.');
    exitCode = 2;
    return;
  }

  final calibrator = Calibrator(ffmpeg);
  final report = await calibrator.analyze(chartPath: chart, returnedPath: returned);

  stdout.writeln('Measured:');
  stdout.writeln('  chart    ${report.chart.resolution}  '
      '${(report.chart.bitrate / 1e6).toStringAsFixed(2)} Mbps  '
      '${_mb(report.chart.sizeBytes)} MB');
  stdout.writeln('  returned ${report.returned.resolution}  '
      '${(report.returned.bitrate / 1e6).toStringAsFixed(2)} Mbps  '
      '${_mb(report.returned.sizeBytes)} MB');
  for (final v in report.verdicts) {
    stdout.writeln('  · $v');
  }
  stdout.writeln(report.passedThrough
      ? '  → This device passes status media through.'
      : '  → This device re-encodes status media.');

  final profilePath = args.optional('write-profile');
  if (profilePath != null) {
    await calibrator.writeDeviceProfile(report, profilePath);
    stdout.writeln('  Device profile written: $profilePath');
  }
}

class _Args {
  _Args(this.positional, this._flags);
  final List<String> positional;
  final Map<String, String> _flags;

  bool flag(String name) => _flags.containsKey(name);
  String? optional(String name) => _flags[name];
  String string(String name, String fallback) => _flags[name] ?? fallback;
  double? number(String name) => double.tryParse(_flags[name] ?? '');
}

_Args _parse(List<String> argv) {
  final positional = <String>[];
  final flags = <String, String>{};
  const valued = {
    'profile', 'fill', 'out', 'size-mb', 'bitrate', 'segment', 'crf',
    'preset', 'photo', 'still-seconds', 'size', 'chart', 'returned',
    'write-profile',
  };

  for (var i = 0; i < argv.length; i++) {
    final arg = argv[i];
    if (!arg.startsWith('--')) {
      positional.add(arg);
      continue;
    }
    final body = arg.substring(2);
    if (body.contains('=')) {
      final parts = body.split('=');
      flags[parts.first] = parts.sublist(1).join('=');
      continue;
    }
    if (valued.contains(body) && i + 1 < argv.length && !argv[i + 1].startsWith('--')) {
      flags[body] = argv[++i];
    } else {
      flags[body] = '';
    }
  }
  return _Args(positional, flags);
}

String _mb(int bytes) => (bytes / 1000000).toStringAsFixed(1);
String _clock(double seconds) {
  final s = seconds.round();
  final m = s ~/ 60;
  final r = s % 60;
  return '$m:${r.toString().padLeft(2, '0')}';
}
