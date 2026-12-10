import 'dart:convert';
import 'dart:io';
import 'package:integration_test/integration_test_driver.dart';

Future<void> main() async {
  final directory = Directory('build/live-verification')
    ..createSync(recursive: true);
  await integrationDriver(
    responseDataCallback: (data) async {
      // Screenshot bytes stay in PNG files; credentials never enter reportData.
      await File('${directory.path}/assistant-live-report.json').writeAsString(
          const JsonEncoder.withIndent('  ').convert(data?['live_answers']));
    },
  );
}
