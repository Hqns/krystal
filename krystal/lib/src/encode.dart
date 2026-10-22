/// Encoding pipeline: plan → ffmpeg → verified output.
library;

import 'dart:io';

import 'ffmpeg.dart';
import 'filters.dart';
import 'models.dart';
import 'motion.dart';
import 'plan.dart';
import 'probe.dart';

class EncodeOptions {
  const EncodeOptions({
    this.fill = 'fit',
    this.sharpen = false,
    this.toneMapHdr = true,
    this.twoPass = true,
    this.normalizeAudio = false,
    this.still = true,
    this.stillSeconds = 4,
    this.jpegPhoto = false,
    this.jpegQuality = 2,
    this.bitrateOverride,
    this.segmentSeconds,
    this.presetOverride,
    this.crfOverride,
  });

  final String fill;

  /// Off by default. Acutance added here becomes ringing at this bitrate.
  final bool sharpen;
  final bool toneMapHdr;

  /// Two-pass ABR. A CRF encode wanders and the gate is unforgiving.
  final bool twoPass;
  final bool normalizeAudio;

  /// Photos become a short silent clip (highest surviving sharpness).
  final bool still;
  final double stillSeconds;

  /// Photos stay photos. Measured to cap the long edge near 1080, so this is
  /// a compatibility path, not the quality path.
  final bool jpegPhoto;
  final int jpegQuality;

  final int? bitrateOverride;
  final double? segmentSeconds;
  final String? presetOverride;
  final int? crfOverride;
}

class Encoder {
  Encoder(this.ffmpeg)
      : _probe = Probe(ffmpeg),
        _planner = const Planner();

  final Ffmpeg ffmpeg;
  final Probe _probe;
  final Planner _planner;

  static const _retryFactors = [1.0, 0.94, 0.88];

  Future<EncodeResult> encode(
    String input,
    StatusProfile profile, {
    EncodeOptions options = const EncodeOptions(),
    String? outputDir,
    void Function(double progress, String label)? onProgress,
  }) async {
    final info = await _probe.inspect(input);
    final warnings = <String>[];

    if (info.kind == SourceKind.image && options.jpegPhoto) {
      return _encodeJpeg(info, profile, options, outputDir, warnings);
    }

    final motion = info.kind == SourceKind.video
        ? MotionClass.fromScore(await MotionAnalyzer(ffmpeg).score(input))
        : MotionClass.still;

    final cuts =
        info.kind == SourceKind.video && info.duration > profile.maxSegment
            ? await ffmpeg.sceneCuts(input)
            : <double>[];

    final plan = _planner.plan(
      info,
      profile,
      fill: options.fill,
      segmentSeconds: options.segmentSeconds,
      sceneCuts: cuts,
      overrideBitrate: options.bitrateOverride,
      motion: motion,
    );

    final dir = outputDir ?? File(input).parent.path;
    await Directory(dir).create(recursive: true);
    final base = _baseName(input);

    if (plan.isPassThrough) {
      final out = _join(dir, '${base}_krystal.mp4');
      await File(input).copy(out);
      final outInfo = await _probe.inspect(out);
      warnings.add(
        'Under the gate at ${(info.bitrate / 1000).round()} kbps. '
        'Handed over untouched, not re-encoded.',
      );
      return EncodeResult([out], [outInfo], warnings);
    }

    final graph = FilterBuilder(hasZscale: await ffmpeg.hasZscale).build(
      plan,
      sharpen: options.sharpen,
      toneMapHdr: options.toneMapHdr,
      fill: options.fill,
    );
    warnings.addAll(graph.warnings);

    if (info.kind == SourceKind.image) {
      final out = _join(dir, '${base}_krystal_still.mp4');
      var outInfo = await _encodeStillVerified(
        info: info,
        template: plan,
        graph: graph,
        options: options,
        output: out,
        onProgress: onProgress,
        warnings: warnings,
      );
      _checkOutputs([outInfo], warnings);
      return EncodeResult([out], [outInfo], warnings, referenceGraph: graph.graph);
    }

    final outputs = <String>[];
    final infos = <MediaInfo>[];
    for (var attempt = 0; attempt < _retryFactors.length; attempt++) {
      final attemptPlan = attempt == 0
          ? plan
          : _planner.plan(
              info,
              profile,
              fill: options.fill,
              segmentSeconds: options.segmentSeconds,
              sceneCuts: cuts,
              overrideBitrate: (plan.videoBitrate * _retryFactors[attempt]).round(),
              motion: motion,
            );

      outputs.clear();
      infos.clear();
      for (final segment in attemptPlan.segments) {
        final suffix = attemptPlan.segments.length > 1 ? '_p${segment.index}' : '';
        final out = _join(dir, '${base}_krystal$suffix.mp4');
        await _encodeVideoSegment(
          input: input,
          plan: attemptPlan,
          graph: graph,
          options: options,
          segment: segment,
          output: out,
          onProgress: (p, speed) {
            final overall = (segment.index - 1 + p) / attemptPlan.segments.length;
            onProgress?.call(overall.clamp(0.0, 1.0), speed);
          },
        );
        outputs.add(out);
        infos.add(await _probe.inspect(out));
      }

      final over = infos.where((o) => o.bitrate > Gate.highestPass).toList();
      if (over.isEmpty) break;

      if (attempt < _retryFactors.length - 1) {
        warnings.add(
          'Landed at ${(over.first.bitrate / 1000).round()} kbps, above the '
          'measured wall. Re-encoding at a lower target.',
        );
      } else {
        warnings.add(
          'Could not get under the gate after three attempts. '
          'WhatsApp will re-encode this file to 720x1280.',
        );
      }
    }

    _checkOutputs(infos, warnings);
    return EncodeResult(outputs, infos, warnings, referenceGraph: graph.graph);
  }

  Future<MediaInfo> _encodeStillVerified({
    required MediaInfo info,
    required EncodePlan template,
    required FilterGraph graph,
    required EncodeOptions options,
    required String output,
    required void Function(double progress, String label)? onProgress,
    required List<String> warnings,
  }) async {
    var plan = template;
    var outInfo = const MediaInfo.empty();
    for (var attempt = 0; attempt < _retryFactors.length; attempt++) {
      if (attempt > 0) {
        plan = EncodePlan(
          info: template.info,
          profile: template.profile,
          kind: template.kind,
          segments: template.segments,
          targetWidth: template.targetWidth,
          targetHeight: template.targetHeight,
          videoBitrate: (template.videoBitrate * _retryFactors[attempt]).round(),
          fill: template.fill,
          motion: template.motion,
        );
      }
      await _encodeStill(
        info: info,
        plan: plan,
        graph: graph,
        options: options,
        output: output,
        onProgress: onProgress,
      );
      outInfo = await _probe.inspect(output);
      if (outInfo.bitrate <= Gate.highestPass) return outInfo;
      if (attempt < _retryFactors.length - 1) {
        warnings.add(
          'Still landed at ${(outInfo.bitrate / 1000).round()} kbps. '
          'Re-encoding at a lower target.',
        );
      }
    }
    return outInfo;
  }

  void _checkOutputs(List<MediaInfo> infos, List<String> warnings) {
    for (final out in infos) {
      if (out.sizeBytes > Gate.maxBytes) {
        warnings.add(
          '${_baseName(out.path)} is ${_mb(out.sizeBytes)} MB, over the '
          '${_mb(Gate.maxBytes)} MB budget.',
        );
      }
      if (out.bitrate > Gate.highestPass) {
        warnings.add(
          '${_baseName(out.path)} averages ${(out.bitrate / 1000).round()} kbps, '
          'above the highest measured pass of '
          '${(Gate.highestPass / 1000).round()} kbps.',
        );
      }
    }
  }

  Future<void> _encodeVideoSegment({
    required String input,
    required EncodePlan plan,
    required FilterGraph graph,
    required EncodeOptions options,
    required SegmentPlan segment,
    required String output,
    void Function(double progress, String speed)? onProgress,
  }) async {
    final silent = !plan.info.hasAudio;
    final inputArgs = <String>[
      '-ss', segment.start.toStringAsFixed(3),
      '-t', segment.duration.toStringAsFixed(3),
      '-i', input,
      if (silent) ...[
        '-f', 'lavfi',
        '-t', segment.duration.toStringAsFixed(3),
        '-i', 'anullsrc=r=48000:cl=stereo',
      ],
      '-filter_complex', graph.graph,
      '-map', '[v]',
      if (silent) ...['-map', '1:a:0'] else ...['-map', '0:a:0?'],
    ];

    final videoArgs = _videoCodecArgs(plan, options);
    final audioArgs = _audioArgs(plan, options);

    if (!options.twoPass) {
      final args = <String>[
        '-y', '-hide_banner', '-loglevel', 'error',
        '-progress', 'pipe:1', '-nostats',
        ...inputArgs,
        ...videoArgs,
        ...audioArgs,
        ..._containerArgs(),
        output,
      ];
      await ffmpeg.run(args, totalSeconds: segment.duration, onProgress: onProgress);
      return;
    }

    final log = _join(Directory.systemTemp.path, 'krystal_pass');
    final rate = plan.videoBitrate;
    final passVideo = [
      '-c:v', 'libx264',
      '-preset', options.presetOverride ?? plan.profile.preset,
      '-b:v', '$rate',
      '-maxrate', '${(rate * 1.1).floor()}',
      '-bufsize', '${rate * 2}',
      ...videoArgs.skipWhile((a) => a != '-profile:v'),
    ];

    final first = <String>[
      '-y', '-hide_banner', '-loglevel', 'error',
      ...inputArgs,
      ...passVideo,
      '-pass', '1',
      '-passlogfile', log,
      '-an',
      '-f', 'null',
      Ffmpeg.nullSink,
    ];
    await ffmpeg.run(first, totalSeconds: segment.duration);

    final second = <String>[
      '-y', '-hide_banner', '-loglevel', 'error',
      '-progress', 'pipe:1', '-nostats',
      ...inputArgs,
      ...passVideo,
      '-pass', '2',
      '-passlogfile', log,
      ...audioArgs,
      ..._containerArgs(),
      output,
    ];
    await ffmpeg.run(second, totalSeconds: segment.duration, onProgress: onProgress);
  }

  Future<void> _encodeStill({
    required MediaInfo info,
    required EncodePlan plan,
    required FilterGraph graph,
    required EncodeOptions options,
    required String output,
    void Function(double progress, String label)? onProgress,
  }) async {
    final seconds = options.stillSeconds;
    final t = seconds.toStringAsFixed(2);
    final base = <String>[
      '-y', '-hide_banner', '-loglevel', 'error',
      '-progress', 'pipe:1', '-nostats',
      '-loop', '1',
      '-framerate', '${plan.profile.fps}',
      '-t', t,
      '-i', info.path,
      '-f', 'lavfi',
      '-t', t,
      '-i', 'anullsrc=r=48000:cl=stereo',
      '-filter_complex', graph.graph,
      '-map', '[v]',
      '-map', '1:a:0',
    ];

    final rate = plan.videoBitrate;
    final videoArgs = [
      '-c:v', 'libx264',
      '-preset', options.presetOverride ?? 'fast',
      '-tune', 'stillimage',
      '-b:v', '$rate',
      '-maxrate', '${(rate * 1.1).floor()}',
      '-bufsize', '${rate * 2}',
      '-profile:v', plan.profile.h264Profile,
      '-level', plan.profile.h264Level,
      '-g', '${plan.profile.gop}',
      '-pix_fmt', 'yuv420p',
    ];
    final audioArgs = _audioArgs(plan, options);

    if (!options.twoPass) {
      await ffmpeg.run([
        ...base,
        ...videoArgs,
        ...audioArgs,
        ..._containerArgs(),
        output,
      ], totalSeconds: seconds, onProgress: onProgress);
      return;
    }

    final log = _join(Directory.systemTemp.path, 'krystal_still_pass');
    await ffmpeg.run([
      ...base,
      ...videoArgs,
      '-pass', '1',
      '-passlogfile', log,
      '-an',
      '-f', 'null',
      Ffmpeg.nullSink,
    ], totalSeconds: seconds);

    await ffmpeg.run([
      ...base,
      ...videoArgs,
      '-pass', '2',
      '-passlogfile', log,
      ...audioArgs,
      ..._containerArgs(),
      output,
    ], totalSeconds: seconds, onProgress: onProgress);
  }

  Future<EncodeResult> _encodeJpeg(
    MediaInfo info,
    StatusProfile profile,
    EncodeOptions options,
    String? outputDir,
    List<String> warnings,
  ) async {
    final plan = _planner.plan(info, profile, fill: options.fill);
    final graph = FilterBuilder(hasZscale: await ffmpeg.hasZscale).build(
      plan,
      sharpen: options.sharpen,
      toneMapHdr: options.toneMapHdr,
      fill: options.fill,
    );
    warnings.addAll(graph.warnings);

    final dir = outputDir ?? File(info.path).parent.path;
    await Directory(dir).create(recursive: true);
    final out = _join(dir, '${_baseName(info.path)}_krystal_photo.jpg');
    final photoGraph = graph.graph
        .replaceAll(RegExp(r'fps=\d+,'), '')
        .replaceAll(RegExp(r',fps=\d+'), '');
    final args = <String>[
      '-y', '-hide_banner', '-loglevel', 'error',
      '-i', info.path,
      '-filter_complex', photoGraph,
      '-map', '[v]',
      '-frames:v', '1',
      '-q:v', '${options.jpegQuality}',
      out,
    ];
    await ffmpeg.run(args);
    final outInfo = await _probe.inspect(out);
    return EncodeResult([out], [outInfo], warnings);
  }

  List<String> _videoCodecArgs(EncodePlan plan, EncodeOptions options) {
    const x264 = 'aq-mode=3:aq-strength=1.0:psy-rd=1.0,0.15:'
        'deblock=-1,-1:chroma-qp-offset=-2:ref=2:bframes=2';
    return [
      '-c:v', 'libx264',
      '-preset', options.presetOverride ?? plan.profile.preset,
      if (!options.twoPass) ...['-crf', '${options.crfOverride ?? plan.profile.crf}'],
      if (!options.twoPass) ...[
        '-maxrate', '${plan.videoBitrate}',
        '-bufsize', '${plan.videoBitrate * 2}',
      ],
      '-profile:v', plan.profile.h264Profile,
      '-level', plan.profile.h264Level,
      '-g', '${plan.profile.gop}',
      '-keyint_min', '${plan.profile.gop ~/ 2}',
      '-sc_threshold', '40',
      '-x264-params', x264,
      '-pix_fmt', 'yuv420p',
      '-color_primaries', 'bt709',
      '-color_trc', 'bt709',
      '-colorspace', 'bt709',
      '-color_range', 'tv',
    ];
  }

  List<String> _audioArgs(EncodePlan plan, EncodeOptions options) {
    return [
      '-c:a', 'aac',
      '-b:a', '${plan.profile.audioBitrate}',
      '-ar', '48000',
      '-ac', '2',
      if (options.normalizeAudio) ...['-af', 'loudnorm=I=-16:TP=-1.5:LRA=11'],
    ];
  }

  List<String> _containerArgs() => [
        '-movflags', '+faststart',
        '-brand', 'mp42',
        '-map_metadata', '-1',
      ];

  static String _baseName(String path) {
    final name = path.split(RegExp(r'[\\/]')).last;
    final dot = name.lastIndexOf('.');
    return dot > 0 ? name.substring(0, dot) : name;
  }

  static String _join(String dir, String name) => dir.endsWith(Platform.pathSeparator)
      ? '$dir$name'
      : '$dir${Platform.pathSeparator}$name';

  static String _mb(int bytes) => (bytes / 1000000).toStringAsFixed(1);
}
