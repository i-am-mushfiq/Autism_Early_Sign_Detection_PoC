import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:sanket_mobile/assistant/assistant_client.dart';
import 'package:sanket_mobile/l10n/locale_scope.dart';
import 'package:sanket_mobile/l10n/strings.dart';
import 'package:sanket_mobile/presentation/screens/assistant_screen.dart';
import 'package:sanket_mobile/presentation/screens/home_screen.dart';
import 'package:sanket_mobile/core/session_repository.dart';
import 'package:sanket_mobile/runtime/session_controller.dart';

import 'support/fakes.dart';

class FakeAssistant implements AssistantClient {
  int calls = 0;
  String? language;
  List<ChatTurn> context = [];
  Object? failure;
  Completer<AssistantReply>? pending;
  bool closed = false;
  @override
  Future<AssistantReply> send(
      {required String message,
      required String language,
      required String token,
      required bool consent,
      required List<ChatTurn> context}) async {
    if (!consent) throw StateError('No consent');
    calls++;
    this.language = language;
    this.context = context;
    if (failure != null) throw failure!;
    if (pending != null) return pending!.future;
    return AssistantReply(
        answer: language == 'bn'
            ? 'সংকেত রোগ নির্ণয় করে না।'
            : 'Sanket does not diagnose.',
        status: 'answered',
        requestId: 'test-request',
        sources: [
          AssistantSource(
              title: 'Sanket README',
              url: Uri.parse(
                  'https://github.com/irfanAbir1231/Autism_Early_Sign_Detection_PoC'),
              publisher: 'Sanket',
              ageGroup: '18–36 months')
        ]);
  }

  @override
  void close() {
    closed = true;
  }
}

Future<void> mount(WidgetTester tester, FakeAssistant fake,
    {AppLanguage language = AppLanguage.en}) async {
  await tester.pumpWidget(LocaleScope(
      strings: Strings(language),
      child: MaterialApp(home: AssistantScreen(client: fake))));
  await tester.pumpAndSettle();
}

Future<void> agree(WidgetTester tester, Strings s) async {
  await tester.enterText(
      find.byType(TextField), 'caregiver-test-token-${'x' * 32}');
  await tester.pump();
  await tester.ensureVisible(find.text(s(T.assistantAgree)));
  await tester.tap(find.text(s(T.assistantAgree)));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets(
      'home Assistant button opens caregiver consent; decline returns home',
      (tester) async {
    final session = SessionController(
        repository: SessionRepository(MemoryStore()),
        sensorFactory: () => FakeSensorHub(),
        permissions: FakePermissions());
    addTearDown(session.dispose);
    await tester.pumpWidget(MaterialApp(
        home: Scaffold(
            body: HomeScreen(
                session: session,
                onStart: () {},
                onStartTour: () {},
                onOpenLatest: (_) {}))));
    final entry = find.text(T.assistant.en);
    await tester.ensureVisible(entry);
    await tester.tap(entry);
    await tester.pumpAndSettle();
    expect(find.byType(AssistantScreen), findsOneWidget);
    expect(find.text(T.assistantPrivacy.en), findsOneWidget);
    final decline = find.text(T.assistantDecline.en);
    await tester.ensureVisible(decline);
    await tester.tap(decline);
    await tester.pumpAndSettle();
    expect(find.byType(AssistantScreen), findsNothing);
    expect(find.byType(HomeScreen), findsOneWidget);
  });
  testWidgets(
      'no cloud call before explicit consent; clear withdraws consent and erases chat',
      (tester) async {
    final fake = FakeAssistant();
    const s = Strings(AppLanguage.en);
    await mount(tester, fake);
    expect(find.text(s(T.assistantPrivacy)), findsOneWidget);
    expect(fake.calls, 0);
    expect(find.byTooltip(s(T.assistantSend)), findsNothing);
    await agree(tester, s);
    expect(fake.calls, 0);
    await tester.tap(find.text(s(T.assistantAppQuestion)));
    await tester.pumpAndSettle();
    expect(fake.calls, 1);
    expect(fake.context, isEmpty);
    expect(find.text('Sanket does not diagnose.'), findsOneWidget);
    expect(find.text('Sanket: Sanket README'), findsOneWidget);
    await tester.tap(find.byTooltip(s(T.assistantClear)));
    await tester.pumpAndSettle();
    expect(find.text(s(T.assistantPrivacy)), findsOneWidget);
    expect(find.text('Sanket does not diagnose.'), findsNothing);
    expect(tester.widget<TextField>(find.byType(TextField)).controller!.text,
        isEmpty);
    await tester.pumpWidget(const SizedBox());
    expect(fake.closed, isTrue);
  });

  testWidgets('Bangla UI sends selected language and renders answer',
      (tester) async {
    final fake = FakeAssistant();
    const s = Strings(AppLanguage.bn);
    await mount(tester, fake, language: AppLanguage.bn);
    expect(find.text('সহায়ক'), findsOneWidget);
    await agree(tester, s);
    await tester.tap(find.text(s(T.assistantAdhdQuestion)));
    await tester.pumpAndSettle();
    expect(fake.language, 'bn');
    expect(find.text('সংকেত রোগ নির্ণয় করে না।'), findsOneWidget);
  });

  testWidgets('retry recovers without duplicating failed message',
      (tester) async {
    final fake = FakeAssistant()
      ..failure = const AssistantException(AssistantFailure.offline);
    const s = Strings(AppLanguage.en);
    await mount(tester, fake);
    await agree(tester, s);
    await tester.tap(find.text(s(T.assistantAppQuestion)));
    await tester.pumpAndSettle();
    expect(find.text(s(T.assistantOffline)), findsOneWidget);
    fake.failure = null;
    await tester.tap(find.text(s(T.tryAgain)));
    await tester.pumpAndSettle();
    expect(fake.calls, 2);
    expect(fake.context, isEmpty);
    expect(find.text(s(T.assistantAppQuestion)), findsOneWidget);
    expect(find.text('Sanket does not diagnose.'), findsOneWidget);
  });

  testWidgets(
      'loading and stale completion after clear never restore private chat',
      (tester) async {
    final fake = FakeAssistant()..pending = Completer<AssistantReply>();
    const s = Strings(AppLanguage.en);
    await mount(tester, fake);
    await agree(tester, s);
    await tester.tap(find.text(s(T.assistantAppQuestion)));
    await tester.pump();
    expect(find.text(s(T.assistantThinking)), findsOneWidget);
    await tester.tap(find.byTooltip(s(T.assistantClear)));
    await tester.pumpAndSettle();
    fake.pending!.complete(const AssistantReply(
        answer: 'PRIVATE stale answer',
        status: 'insufficient_evidence',
        requestId: 'r'));
    await tester.pumpAndSettle();
    expect(find.text('PRIVATE stale answer'), findsNothing);
    expect(find.text(s(T.assistantPrivacy)), findsOneWidget);
  });

  test(
      'HTTP contract carries only chat and consent; credentials are per request',
      () async {
    late Map<String, dynamic> body;
    final client = HttpAssistantClient(
        baseUrl: 'https://assistant.example',
        client: MockClient((request) async {
          body = jsonDecode(request.body) as Map<String, dynamic>;
          expect(request.url.path, '/v1/chat');
          expect(request.headers['Authorization'],
              'Bearer private-caregiver-token');
          return http.Response(
              jsonEncode({
                'answer': 'Evidence unavailable',
                'status': 'insufficient_evidence',
                'sources': [],
                'request_id': 'safe-id'
              }),
              200);
        }));
    final reply = await client.send(
        message: 'Question',
        language: 'bn',
        token: 'private-caregiver-token',
        consent: true,
        context: []);
    expect(body.keys.toSet(), {'message', 'language', 'consent', 'context'});
    expect(reply.status, 'insufficient_evidence');
    await expectLater(
        client.send(
            message: 'Question',
            language: 'en',
            token: '',
            consent: false,
            context: []),
        throwsStateError);
    client.close();
  });

  for (final entry in {
    401: AssistantFailure.unauthorized,
    429: AssistantFailure.quota,
    503: AssistantFailure.unavailable,
    504: AssistantFailure.timeout
  }.entries) {
    test('HTTP ${entry.key} maps to recoverable failure', () async {
      final client = HttpAssistantClient(
          baseUrl: 'https://assistant.example',
          client: MockClient((_) async => http.Response('{}', entry.key)));
      await expectLater(
          client.send(
              message: 'Question',
              language: 'en',
              token: 'token',
              consent: true,
              context: []),
          throwsA(isA<AssistantException>()
              .having((e) => e.failure, 'failure', entry.value)));
      client.close();
    });
  }

  test(
      'network failure, deadline, insecure config and invalid sources fail clearly',
      () async {
    for (final failure in [
      const SocketException('offline'),
      TimeoutException('deadline')
    ]) {
      final client = HttpAssistantClient(
          baseUrl: 'https://assistant.example',
          client: MockClient((_) async => throw failure));
      await expectLater(
          client.send(
              message: 'Question',
              language: 'en',
              token: 'token',
              consent: true,
              context: []),
          throwsA(isA<AssistantException>().having(
              (e) => e.failure,
              'failure',
              failure is SocketException
                  ? AssistantFailure.offline
                  : AssistantFailure.timeout)));
      client.close();
    }
    final insecure = HttpAssistantClient(baseUrl: 'http://assistant.example');
    await expectLater(
        insecure.send(
            message: 'x',
            language: 'en',
            token: 'token',
            consent: true,
            context: []),
        throwsA(isA<AssistantException>().having(
            (e) => e.failure, 'failure', AssistantFailure.notConfigured)));
    insecure.close();
    final invalid = HttpAssistantClient(
        baseUrl: 'https://assistant.example',
        client: MockClient((_) async => http.Response(
            jsonEncode({
              'answer': 'Answer',
              'status': 'answered',
              'request_id': 'r',
              'sources': [
                {
                  'title': 'Fake',
                  'url': 'https://evil.example',
                  'publisher': 'Fake',
                  'age_group': 'all'
                }
              ]
            }),
            200)));
    await expectLater(
        invalid.send(
            message: 'x',
            language: 'en',
            token: 'token',
            consent: true,
            context: []),
        throwsA(isA<AssistantException>()));
    invalid.close();
  });
}
