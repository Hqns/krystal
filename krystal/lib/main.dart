import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:image_picker/image_picker.dart';

import 'mobile/krystal_job.dart';
import 'src/models.dart';

void main() => runApp(const KrystalApp());

class KrystalApp extends StatelessWidget {
  const KrystalApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Krystal',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        useMaterial3: true,
        brightness: Brightness.dark,
        colorSchemeSeed: const Color(0xFF8C7BFF),
        scaffoldBackgroundColor: const Color(0xFF0B0B10),
      ),
      home: const HomePage(),
    );
  }
}

class HomePage extends StatefulWidget {
  const HomePage({super.key});

  @override
  State<HomePage> createState() => _HomePageState();
}

class _HomePageState extends State<HomePage> {
  final _job = KrystalJob();
  final _picker = ImagePicker();
  static const _share = MethodChannel('com.hanspxl.myshine/share');

  @override
  void dispose() {
    _job.dispose();
    super.dispose();
  }

  Future<void> _pickAndEncode() async {
    try {
      final picked = await _picker.pickMedia();
      if (picked == null) return;
      await _job.encode(picked.path);
    } on PlatformException catch (e) {
      _toast('Could not open the gallery: ${e.message ?? e.code}');
    }
  }

  Future<void> _shareResult() async {
    final res = _job.result;
    if (res == null || res.outputs.isEmpty) return;
    await _sharePath(res.outputs.first);
  }

  Future<void> _sharePath(String path) async {
    try {
      await _share.invokeMethod('shareVideo', {'path': path});
    } on PlatformException catch (e) {
      _toast('Could not open the share sheet: ${e.message ?? e.code}');
    }
  }

  void _toast(String message) {
    if (!mounted) return;
    ScaffoldMessenger.of(context)
        .showSnackBar(SnackBar(content: Text(message)));
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      body: SafeArea(
        child: AnimatedBuilder(
          animation: _job,
          builder: (context, _) {
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Padding(
                  padding: const EdgeInsets.fromLTRB(24, 32, 24, 0),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'Krystal',
                        style: theme.textTheme.displaySmall?.copyWith(
                          fontWeight: FontWeight.w700,
                          letterSpacing: -1.5,
                        ),
                      ),
                      const SizedBox(height: 6),
                      Text(
                        'WhatsApp status at the quality it actually accepts.',
                        style: theme.textTheme.bodyLarge?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant,
                        ),
                      ),
                    ],
                  ),
                ),
                Expanded(
                  child: SingleChildScrollView(
                    padding: const EdgeInsets.fromLTRB(24, 24, 24, 24),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        const _GateCard(),
                        const SizedBox(height: 16),
                        ..._body(theme),
                      ],
                    ),
                  ),
                ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(24, 0, 24, 20),
                  child: _actions(theme),
                ),
              ],
            );
          },
        ),
      ),
    );
  }

  List<Widget> _body(ThemeData theme) {
    switch (_job.stage) {
      case JobStage.idle:
        return [
          _Panel(
            child: Text(
              'Pick a video or photo. Krystal measures the motion, chooses the '
              'geometry that fits under the gate, and encodes once. Nothing is '
              're-encoded by WhatsApp after that.',
              style: theme.textTheme.bodyMedium?.copyWith(
                color: theme.colorScheme.onSurfaceVariant,
                height: 1.5,
              ),
            ),
          ),
        ];

      case JobStage.running:
        return [
          _Panel(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  _job.sourceName ?? 'Preparing',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: theme.textTheme.titleSmall,
                ),
                const SizedBox(height: 16),
                Text(
                  '${(_job.progress * 100).round()}%',
                  style: theme.textTheme.displaySmall?.copyWith(
                    fontWeight: FontWeight.w600,
                    fontFeatures: const [FontFeature.tabularFigures()],
                  ),
                ),
                const SizedBox(height: 12),
                ClipRRect(
                  borderRadius: BorderRadius.circular(4),
                  child: LinearProgressIndicator(
                    value: _job.progress <= 0 ? null : _job.progress,
                    minHeight: 6,
                    backgroundColor: const Color(0xFF232330),
                  ),
                ),
                const SizedBox(height: 12),
                Text(
                  _job.speed.isEmpty
                      ? 'Two passes: analysis first, then the encode.'
                      : 'Speed ${_job.speed}  ·  keep the app open',
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: theme.colorScheme.onSurfaceVariant,
                  ),
                ),
              ],
            ),
          ),
        ];

      case JobStage.done:
        return [_resultPanel(theme)];

      case JobStage.failed:
        return [
          _Panel(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Encode failed',
                  style: theme.textTheme.titleMedium
                      ?.copyWith(color: theme.colorScheme.error),
                ),
                const SizedBox(height: 8),
                Text(
                  _job.error ?? 'Unknown error',
                  maxLines: 12,
                  overflow: TextOverflow.ellipsis,
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: theme.colorScheme.onSurfaceVariant,
                    height: 1.4,
                  ),
                ),
              ],
            ),
          ),
        ];
    }
  }

  Widget _resultPanel(ThemeData theme) {
    final res = _job.result!;
    final info = res.outputsInfo.first;
    final parts = res.outputs.length;

    return _Panel(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            'READY',
            style: theme.textTheme.labelSmall?.copyWith(
              letterSpacing: 1.6,
              color: theme.colorScheme.onSurfaceVariant,
            ),
          ),
          const SizedBox(height: 12),
          Row(
            crossAxisAlignment: CrossAxisAlignment.baseline,
            textBaseline: TextBaseline.alphabetic,
            children: [
              Text(
                (info.sizeBytes / 1000000).toStringAsFixed(1),
                style: theme.textTheme.displaySmall?.copyWith(
                  fontWeight: FontWeight.w600,
                  fontFeatures: const [FontFeature.tabularFigures()],
                ),
              ),
              const SizedBox(width: 6),
              Text('MB', style: theme.textTheme.titleMedium),
              const Spacer(),
              Text(
                '${info.resolution}  ·  ${(info.bitrate / 1000).round()} kbps',
                style: theme.textTheme.bodySmall?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant,
                ),
              ),
            ],
          ),
          if (parts > 1) ...[
            const SizedBox(height: 14),
            Text(
              'Split into $parts parts',
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.onSurfaceVariant,
              ),
            ),
            for (var i = 0; i < res.outputs.length; i++)
              Row(
                children: [
                  Expanded(
                    child: Text(
                      'Part ${i + 1}  ·  '
                      '${(res.outputsInfo[i].sizeBytes / 1000000).toStringAsFixed(1)} MB',
                      style: theme.textTheme.bodySmall,
                    ),
                  ),
                  TextButton(
                    onPressed: () => _sharePath(res.outputs[i]),
                    child: const Text('Share'),
                  ),
                ],
              ),
          ],
          for (final w in res.warnings) ...[
            const SizedBox(height: 10),
            Text(
              w,
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.onSurfaceVariant,
                height: 1.4,
              ),
            ),
          ],
        ],
      ),
    );
  }

  Widget _actions(ThemeData theme) {
    switch (_job.stage) {
      case JobStage.idle:
        return FilledButton.icon(
          onPressed: _pickAndEncode,
          icon: const Icon(Icons.add_photo_alternate_outlined),
          label: const Text('Choose media'),
          style: FilledButton.styleFrom(
            minimumSize: const Size.fromHeight(56),
            textStyle: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
          ),
        );

      case JobStage.running:
        return OutlinedButton(
          onPressed: _job.cancel,
          style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(56)),
          child: const Text('Cancel'),
        );

      case JobStage.done:
        return Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            FilledButton.icon(
              onPressed: _shareResult,
              icon: const Icon(Icons.ios_share),
              label: const Text('Share to WhatsApp status'),
              style: FilledButton.styleFrom(
                minimumSize: const Size.fromHeight(56),
                textStyle:
                    const TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
              ),
            ),
            const SizedBox(height: 4),
            TextButton(
              onPressed: _job.reset,
              child: const Text('Encode another'),
            ),
          ],
        );

      case JobStage.failed:
        return FilledButton.icon(
          onPressed: _job.reset,
          icon: const Icon(Icons.refresh),
          label: const Text('Try another file'),
          style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(56)),
        );
    }
  }
}

class _GateCard extends StatelessWidget {
  const _GateCard();

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return _Panel(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            'MEASURED GATE',
            style: theme.textTheme.labelSmall?.copyWith(
              letterSpacing: 1.6,
              color: theme.colorScheme.onSurfaceVariant,
            ),
          ),
          const SizedBox(height: 12),
          Row(
            crossAxisAlignment: CrossAxisAlignment.baseline,
            textBaseline: TextBaseline.alphabetic,
            children: [
              Text(
                '${Gate.totalBitrate ~/ 1000}',
                style: theme.textTheme.displayMedium?.copyWith(
                  fontWeight: FontWeight.w600,
                  fontFeatures: const [FontFeature.tabularFigures()],
                ),
              ),
              const SizedBox(width: 6),
              Text('kbps target', style: theme.textTheme.titleMedium),
            ],
          ),
          const SizedBox(height: 12),
          Text(
            'Below ${Gate.highestPass ~/ 1000} kbps WhatsApp hands the file over '
            'untouched. Above it the status is re-encoded to 720×1280, whatever '
            'you uploaded.',
            style: theme.textTheme.bodyMedium?.copyWith(
              color: theme.colorScheme.onSurfaceVariant,
              height: 1.45,
            ),
          ),
        ],
      ),
    );
  }
}

class _Panel extends StatelessWidget {
  const _Panel({required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: const Color(0xFF15151C),
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: const Color(0xFF232330)),
      ),
      child: child,
    );
  }
}
