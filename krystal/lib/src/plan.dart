/// Turns a [MediaInfo] plus a [StatusProfile] into a concrete [EncodePlan].
library;

import 'dart:math';

import 'models.dart';

class Planner {
  const Planner();

  EncodePlan plan(
    MediaInfo info,
    StatusProfile profile, {
    String fill = 'fit',
    double? segmentSeconds,
    List<double> sceneCuts = const [],
    int? overrideBitrate,
    MotionClass motion = MotionClass.general,
  }) {
    final maxSegment = segmentSeconds ?? profile.maxSegment;
    final segments = _segments(info.duration, maxSegment, sceneCuts);

    if (_passesThrough(info, segments, profile, overrideBitrate)) {
      return EncodePlan(
        info: info,
        profile: profile,
        kind: PlanKind.passThrough,
        segments: segments,
        targetWidth: _even(info.width),
        targetHeight: _even(info.height),
        videoBitrate: info.bitrate,
        fill: fill,
        motion: MotionClass.still,
      );
    }

    // A photo has no motion, which is exactly why it can hold 4K at this
    // bitrate. Video gets classified by how much it moves.
    final cls = info.kind == SourceKind.image ? MotionClass.still : motion;
    final (w, h) = fitInto(info, cls.longEdge);

    // Stills gain a silent AAC track, so budget for audio either way.
    final audioBits = info.hasAudio || info.kind == SourceKind.image
        ? profile.audioBitrate
        : 0;
    final room = (profile.maxBitrate * 0.99 - audioBits).floor();
    final bitrate = overrideBitrate != null
        ? min(overrideBitrate, room)
        : room;

    return EncodePlan(
      info: info,
      profile: profile,
      kind: PlanKind.encode,
      segments: segments,
      targetWidth: w,
      targetHeight: h,
      videoBitrate: (bitrate / 1000).floor() * 1000,
      fill: fill,
      motion: cls,
    );
  }

  /// True when the source can be handed over untouched.
  ///
  /// Every condition here exists because failing it would force a decode, and
  /// a decode is the only thing that can make the file worse.
  bool _passesThrough(
    MediaInfo info,
    List<SegmentPlan> segments,
    StatusProfile profile,
    int? overrideBitrate,
  ) {
    if (info.kind != SourceKind.video) return false;
    if (overrideBitrate != null) return false;
    if (segments.length != 1) return false;
    if (segments.first.start > 0.001) return false;
    if (segments.first.duration < info.duration - 0.05) return false;
    if (info.duration <= 0 || info.duration > profile.maxSegment) return false;
    if (info.sizeBytes > profile.maxBytes) return false;

    final v = info.videoCodec.toLowerCase();
    if (v != 'h264' && v != 'avc1') return false;
    if (info.pixelFormat != 'yuv420p' && info.pixelFormat != 'yuvj420p') {
      return false;
    }
    if (info.hasAudio) {
      final a = info.audioCodec.toLowerCase();
      if (a != 'aac') return false;
    }

    return Gate.passesThrough(info.bitrate);
  }

  /// Fit inside a box whose long edge is [longEdge]. Never upscales: a 720p
  /// source re-encoded at 4K spends bits on invented detail.
  (int, int) fitInto(MediaInfo info, int longEdge) {
    var w = info.width.toDouble();
    var h = info.height.toDouble();
    if (info.rotation == 90 || info.rotation == 270) {
      final t = w;
      w = h;
      h = t;
    }
    if (w <= 0 || h <= 0) return (_even(longEdge), _even((longEdge * 9 / 16).round()));

    final srcLong = max(w, h);
    final scale = min(1.0, longEdge / srcLong);
    return (
      _even(max(2, (w * scale).round())),
      _even(max(2, (h * scale).round())),
    );
  }

  List<SegmentPlan> _segments(
    double duration,
    double maxSegment,
    List<double> sceneCuts,
  ) {
    if (duration <= 0) {
      return const [SegmentPlan(index: 1, start: 0, duration: 0)];
    }
    if (duration <= maxSegment) {
      return [SegmentPlan(index: 1, start: 0, duration: duration)];
    }

    final count = (duration / maxSegment).ceil();
    final ideal = <double>[];
    for (var i = 1; i < count; i++) {
      ideal.add(duration * i / count);
    }

    final snapped = <double>[];
    final used = <double>{};
    for (final boundary in ideal) {
      double? best;
      var bestDistance = 1.6;
      for (final cut in sceneCuts) {
        if (used.contains(cut)) continue;
        final d = (cut - boundary).abs();
        if (d < bestDistance) {
          bestDistance = d;
          best = cut;
        }
      }
      if (best != null) {
        used.add(best);
        snapped.add(best);
      } else {
        snapped.add(boundary);
      }
    }
    snapped.sort();

    final points = <double>[0, ...snapped, duration];
    final out = <SegmentPlan>[];
    for (var i = 0; i < points.length - 1; i++) {
      final start = _round(points[i]);
      final end = _round(points[i + 1]);
      if (end - start < 1.0) continue;
      out.add(SegmentPlan(
        index: out.length + 1,
        start: start,
        duration: end - start,
      ));
    }
    return out;
  }

  static int _even(int v) => v.isEven ? v : v - 1;

  static double _round(double v) => (v * 1000).round() / 1000;
}
