/// Builds the filter graph that normalises a source into a status-ready frame.
library;

import 'models.dart';

class FilterGraph {
  FilterGraph(this.graph, {this.warnings = const [], this.toneMapped = false});

  /// A `-filter_complex` value ending in `[v]`.
  final String graph;
  final List<String> warnings;
  final bool toneMapped;
}

class FilterBuilder {
  const FilterBuilder({required this.hasZscale});

  final bool hasZscale;

  FilterGraph build(
    EncodePlan plan, {
    bool sharpen = true,
    bool toneMapHdr = true,
    String fill = 'blur',
  }) {
    final info = plan.info;
    final w = plan.targetWidth;
    final h = plan.targetHeight;
    final warnings = <String>[];
    final g = StringBuffer();
    var label = '[0:v]';
    var toneMapped = false;

    final hdr = <String>[];
    if (info.isHdr) {
      if (toneMapHdr && hasZscale) {
        hdr.addAll([
          'zscale=t=linear:npl=100',
          'format=gbrpf32le',
          'zscale=p=bt709',
          'tonemap=hable:desat=0',
          'zscale=t=bt709:m=bt709:r=tv',
          'format=yuv420p',
        ]);
        toneMapped = true;
      } else if (toneMapHdr) {
        hdr.add('colorspace=all=bt709:iall=bt2020:fast=1');
        warnings.add(
          'HDR source but this FFmpeg has no zscale: colours will be flattened. '
          'Use a full FFmpeg build for proper tone mapping.',
        );
      } else {
        warnings.add('HDR source passed through without tone mapping.');
      }
    }
    if (hdr.isNotEmpty) {
      g.write('$label${hdr.join(',')}[pre];');
      label = '[pre]';
    }

    // JPEG and other full-range sources must be brought into limited range
    // before encoding, or the file ships tagged yuvj420p and players disagree
    // about its contrast.
    if (info.pixelFormat.startsWith('yuvj')) {
      g.write('$label scale=in_range=pc:out_range=tv[ran];');
      label = '[ran]';
    }

    switch (fill) {
      case 'crop':
        g.write(
          '$label scale=$w:$h:force_original_aspect_ratio=increase:'
          'flags=lanczos+accurate_rnd+full_chroma_int,crop=$w:$h,setsar=1[geo];',
        );
        label = '[geo]';
        break;
      case 'blur':
        final (fw, fh) = _fit(info, w, h);
        g.write('$label split=2[bg][fg];');
        g.write(
          '[bg]scale=$w:$h:force_original_aspect_ratio=increase:flags=lanczos,'
          'crop=$w:$h,gblur=sigma=42,eq=brightness=-0.07:saturation=0.92,setsar=1[bgb];',
        );
        g.write(
          '[fg]scale=$fw:$fh:flags=lanczos+accurate_rnd+full_chroma_int,setsar=1[fgc];',
        );
        g.write('[bgb][fgc]overlay=(W-w)/2:(H-h)/2:format=auto[ov];');
        label = '[ov]';
        break;
      default:
        g.write(
          '$label scale=$w:$h:force_original_aspect_ratio=decrease:'
          'flags=lanczos+accurate_rnd+full_chroma_int,'
          'pad=$w:$h:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1[geo];',
        );
        label = '[geo]';
        break;
    }

    if (sharpen) {
      // Luma only: enough to restore acutance after downscaling without ringing.
      g.write('$label unsharp=5:5:0.45:5:5:0.0[sh];');
      label = '[sh]';
    }

    g.write('$label fps=${plan.profile.fps},format=yuv420p,setsar=1[v]');
    return FilterGraph(g.toString(), warnings: warnings, toneMapped: toneMapped);
  }

  /// The largest even box inside w×h that keeps the source aspect.
  (int, int) _fit(MediaInfo info, int w, int h) {
    var sw = info.width.toDouble();
    var sh = info.height.toDouble();
    if (info.rotation == 90 || info.rotation == 270) {
      final t = sw;
      sw = sh;
      sh = t;
    }
    if (sw <= 0 || sh <= 0) return (w, h);
    final srcAspect = sw / sh;
    final boxAspect = w / h;
    int fw;
    int fh;
    if (srcAspect > boxAspect) {
      fw = w;
      fh = (w / srcAspect).round();
    } else {
      fh = h;
      fw = (h * srcAspect).round();
    }
    return (fw.isEven ? fw : fw - 1, fh.isEven ? fh : fh - 1);
  }
}
