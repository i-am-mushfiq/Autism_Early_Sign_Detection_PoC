import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;

enum AssistantFailure {
  offline,
  timeout,
  quota,
  unauthorized,
  unavailable,
  notConfigured
}

class AssistantException implements Exception {
  const AssistantException(this.failure, {this.requestId});
  final AssistantFailure failure;
  final String? requestId;
}

class ChatTurn {
  const ChatTurn(this.role, this.text);
  final String role;
  final String text;
  Map<String, String> toJson() => {'role': role, 'text': text};
}

class AssistantSource {
  const AssistantSource(
      {required this.title,
      required this.url,
      required this.publisher,
      required this.ageGroup});
  final String title, publisher, ageGroup;
  final Uri url;
}

class AssistantReply {
  const AssistantReply(
      {required this.answer,
      required this.status,
      required this.requestId,
      this.sources = const []});
  final String answer, status, requestId;
  final List<AssistantSource> sources;
}

abstract class AssistantClient {
  Future<AssistantReply> send(
      {required String message,
      required String language,
      required String token,
      required bool consent,
      required List<ChatTurn> context});
  void close();
}

class HttpAssistantClient implements AssistantClient {
  HttpAssistantClient(
      {http.Client? client,
      String? baseUrl,
      this.timeout = const Duration(seconds: 65)})
      : _client = client ?? http.Client(),
        _baseUrl =
            baseUrl ?? const String.fromEnvironment('ASSISTANT_BASE_URL');
  final http.Client _client;
  final String _baseUrl;
  final Duration timeout;

  @override
  Future<AssistantReply> send(
      {required String message,
      required String language,
      required String token,
      required bool consent,
      required List<ChatTurn> context}) async {
    if (!consent) throw StateError('Cloud consent required');
    final base = Uri.tryParse(_baseUrl);
    if (base == null ||
        base.scheme != 'https' ||
        base.host.isEmpty ||
        base.userInfo.isNotEmpty ||
        base.hasQuery ||
        base.hasFragment) {
      throw const AssistantException(AssistantFailure.notConfigured);
    }
    try {
      final response = await _client
          .post(base.resolve('/v1/chat'),
              headers: {
                'Content-Type': 'application/json',
                'Authorization': 'Bearer $token',
              },
              body: jsonEncode({
                'message': message,
                'language': language,
                'consent': true,
                'context': context.map((t) => t.toJson()).toList()
              }))
          .timeout(timeout);
      final requestId = response.headers['x-request-id'];
      if (response.statusCode != 200) {
        throw AssistantException(
            switch (response.statusCode) {
              401 || 403 => AssistantFailure.unauthorized,
              429 => AssistantFailure.quota,
              504 => AssistantFailure.timeout,
              _ => AssistantFailure.unavailable,
            },
            requestId: requestId);
      }
      final data =
          jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>;
      final status = data['status'] as String;
      if (status == 'unavailable') {
        throw AssistantException(AssistantFailure.unavailable,
            requestId: requestId);
      }
      if (!['answered', 'insufficient_evidence'].contains(status)) {
        throw const FormatException();
      }
      final sources = <AssistantSource>[];
      for (final item in data['sources'] as List) {
        final url = Uri.parse(item['url'] as String);
        if (url.scheme != 'https' ||
            url.userInfo.isNotEmpty ||
            !{'www.cdc.gov', 'github.com'}.contains(url.host)) {
          throw const FormatException();
        }
        sources.add(AssistantSource(
            title: item['title'] as String,
            url: url,
            publisher: item['publisher'] as String,
            ageGroup: item['age_group'] as String));
      }
      if (status == 'answered' && sources.isEmpty) {
        throw const FormatException();
      }
      final answer = data['answer'] as String;
      if (answer.trim().isEmpty || answer.length > 4000) {
        throw const FormatException();
      }
      return AssistantReply(
          answer: answer,
          status: status,
          sources: sources,
          requestId: data['request_id'] as String);
    } on TimeoutException {
      throw const AssistantException(AssistantFailure.timeout);
    } on SocketException {
      throw const AssistantException(AssistantFailure.offline);
    } on http.ClientException {
      throw const AssistantException(AssistantFailure.offline);
    } on FormatException {
      throw const AssistantException(AssistantFailure.unavailable);
    } on TypeError {
      throw const AssistantException(AssistantFailure.unavailable);
    }
  }

  @override
  void close() => _client.close();
}
