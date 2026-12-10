// Opt-in, billable end-to-end check. No external-service mocks.
// Trusts ONLY the local test CA, and only in this test entry point.
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:sanket_mobile/l10n/strings.dart';
import 'package:sanket_mobile/main.dart' as app;
import 'package:sanket_mobile/presentation/screens/assistant_screen.dart';
import 'package:sanket_mobile/presentation/screens/home_screen.dart';

class LocalHttpsTrust extends HttpOverrides {
  LocalHttpsTrust(this.pem);
  final String pem;
  @override
  HttpClient createHttpClient(SecurityContext? context) =>
      super.createHttpClient(SecurityContext(withTrustedRoots: true)
        ..setTrustedCertificatesBytes(utf8.encode(pem)));
}

Future<void> waitFor(WidgetTester tester, Finder finder) async {
  final deadline = DateTime.now().add(const Duration(seconds: 85));
  while (finder.evaluate().isEmpty && DateTime.now().isBefore(deadline)) {
    await tester.pump(const Duration(milliseconds: 200));
    await Future<void>.delayed(const Duration(milliseconds: 100));
  }
  expect(finder, findsWidgets);
}

void main() {
  final binding = IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  testWidgets(
      'real caregiver chat retrieves Qdrant evidence and Gemini answers in both languages',
      (tester) async {
    const ca = String.fromEnvironment('ASSISTANT_TEST_CA_B64');
    const token = String.fromEnvironment('ASSISTANT_TEST_TOKEN');
    expect(ca.isNotEmpty && token.length >= 32, isTrue,
        reason:
            'Run backend local_setup and supply the ignored Dart define file.');
    final pem = '-----BEGIN CERTIFICATE-----\n'
        '${RegExp(r".{1,64}").allMatches(ca).map((m) => m.group(0)).join("\n")}\n'
        '-----END CERTIFICATE-----\n';
    HttpOverrides.global = LocalHttpsTrust(pem);
    addTearDown(() => HttpOverrides.global = null);
    final preferences = await SharedPreferences.getInstance();
    // This test runs only in a dedicated emulator; it creates no child profile.
    await preferences.setString('sanket_onboarding_completed_v1', 'true');
    await preferences.setString('sanket_language_v1', 'en');
    app.main();
    await waitFor(tester, find.byType(HomeScreen));
    final results = <String, Object?>{};
    for (final bangla in [false, true]) {
      if (bangla) {
        await tester.tap(find.text('বাংলা'));
        await tester.pumpAndSettle();
      }
      final title = bangla ? T.assistant.bn : T.assistant.en;
      await tester.ensureVisible(find.text(title));
      await tester.tap(find.text(title));
      await tester.pumpAndSettle();
      expect(find.byType(AssistantScreen), findsOneWidget);
      expect(find.text(bangla ? T.assistantPrivacy.bn : T.assistantPrivacy.en),
          findsOneWidget);
      await tester.enterText(find.byType(TextField), token);
      await tester.pump();
      final agree =
          find.text(bangla ? T.assistantAgree.bn : T.assistantAgree.en);
      await tester.ensureVisible(agree);
      await tester.tap(agree);
      await tester.pumpAndSettle();
      await tester.tap(find.text(
          bangla ? T.assistantAppQuestion.bn : T.assistantAppQuestion.en));
      await waitFor(tester,
          find.text(bangla ? T.assistantSources.bn : T.assistantSources.en));
      expect(
          find.text(
              bangla ? T.assistantNoEvidence.bn : T.assistantNoEvidence.en),
          findsNothing);
      final answer = tester
          .widgetList<SelectableText>(find.byType(SelectableText))
          .last
          .data!;
      expect(answer.trim(), isNotEmpty);
      if (bangla) {
        expect(RegExp(r'[ঀ-৿]').hasMatch(answer), isTrue);
      }
      results[bangla ? 'bn' : 'en'] = {
        'answer': answer,
        'source_labels': tester
            .widgetList<TextButton>(find.byType(TextButton))
            .map((button) => button.child)
            .whereType<Text>()
            .map((text) => text.data)
            .toList()
      };
      await tester.ensureVisible(
          find.text(bangla ? T.assistantSources.bn : T.assistantSources.en));
      await tester.pumpAndSettle();
      if (!bangla) {
        await tester.pageBack();
        await tester.pumpAndSettle();
      }
    }
    binding.reportData = {'live_answers': results};
  }, timeout: const Timeout(Duration(minutes: 4)));
}
