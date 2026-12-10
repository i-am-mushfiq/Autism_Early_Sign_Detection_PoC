import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../assistant/assistant_client.dart';
import '../../l10n/locale_scope.dart';
import '../../l10n/strings.dart';
import '../theme.dart';

/// Deliberately owns no SessionController, profile, storage or sensor references.
/// Consent, chat and credentials are ephemeral and scoped to this route.
class AssistantScreen extends StatefulWidget {
  const AssistantScreen({super.key, this.client});
  final AssistantClient? client;

  @override
  State<AssistantScreen> createState() => _AssistantScreenState();
}

class _AssistantScreenState extends State<AssistantScreen> {
  late final AssistantClient _client = widget.client ?? HttpAssistantClient();
  final _input = TextEditingController();
  final _token = TextEditingController();
  final _scroll = ScrollController();
  final _turns = <ChatTurn>[];
  final _replies = <int, AssistantReply>{};
  bool _consent = false, _busy = false;
  int _generation = 0;
  AssistantException? _error;
  String? _failed;

  @override
  void dispose() {
    _generation++;
    _client.close();
    _input.dispose();
    _token.dispose();
    _scroll.dispose();
    super.dispose();
  }

  void _clear() {
    setState(() {
      _generation++;
      _turns.clear();
      _replies.clear();
      _input.clear();
      _token.clear();
      _consent = false;
      _busy = false;
      _error = null;
      _failed = null;
    });
  }

  Future<void> _send(String text, {bool retry = false}) async {
    text = text.trim();
    if (!_consent || _busy || text.isEmpty || text.length > 2000) return;
    final generation = ++_generation;
    final language = context.s.language.name;
    // Only successful, bounded conversation context; never child records.
    final prior = _turns.where((t) => t.text.length <= 2000).toList();
    if (retry && prior.isNotEmpty && prior.last.role == 'user') {
      prior.removeLast();
    }
    final bounded = <ChatTurn>[];
    var length = 0;
    for (final turn in prior.reversed.take(6)) {
      if (length + turn.text.length > 6000) break;
      bounded.insert(0, turn);
      length += turn.text.length;
    }
    setState(() {
      _busy = true;
      _error = null;
      _failed = null;
      if (!retry) _turns.add(ChatTurn('user', text));
      _input.clear();
    });
    try {
      final reply = await _client.send(
          message: text,
          language: language,
          token: _token.text.trim(),
          consent: _consent,
          context: bounded);
      if (!mounted || generation != _generation) return;
      setState(() {
        _replies[_turns.length] = reply;
        _turns.add(ChatTurn('assistant', reply.answer));
      });
    } catch (error) {
      if (!mounted || generation != _generation) return;
      setState(() {
        _failed = text;
        _error = error is AssistantException
            ? error
            : const AssistantException(AssistantFailure.unavailable);
      });
    } finally {
      if (mounted && generation == _generation) {
        setState(() => _busy = false);
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (mounted && _scroll.hasClients) {
            _scroll.animateTo(_scroll.position.maxScrollExtent,
                duration: const Duration(milliseconds: 200),
                curve: Curves.easeOut);
          }
        });
      }
    }
  }

  Future<void> _open(AssistantSource source) async {
    try {
      if (await launchUrl(source.url, mode: LaunchMode.externalApplication)) {
        return;
      }
    } catch (_) {
      // Show a localized error without exposing platform exception details.
    }
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(context.s(T.assistantLinkError))));
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = context.s;
    final errorKey = switch (_error?.failure) {
      AssistantFailure.offline => T.assistantOffline,
      AssistantFailure.timeout => T.assistantTimeout,
      AssistantFailure.quota => T.assistantQuota,
      AssistantFailure.unauthorized => T.assistantUnauthorized,
      AssistantFailure.notConfigured => T.assistantNotConfigured,
      _ => T.assistantUnavailable,
    };
    return Scaffold(
      appBar: AppBar(title: Text(s(T.assistant)), actions: [
        IconButton(
            onPressed: _clear,
            tooltip: s(T.assistantClear),
            icon: const Icon(Icons.delete_outline)),
      ]),
      body: SafeArea(
          child: Column(children: [
        Padding(
            padding: const EdgeInsets.all(12),
            child: Text(s(T.assistantNotice))),
        if (!_consent)
          Expanded(
              child: SingleChildScrollView(
                  padding: const EdgeInsets.all(20),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Text(s(T.assistantPrivacy)),
                      const SizedBox(height: 16),
                      Text(s(T.assistantTokenHelp)),
                      const SizedBox(height: 8),
                      TextField(
                          controller: _token,
                          obscureText: true,
                          autocorrect: false,
                          enableSuggestions: false,
                          maxLength: 256,
                          decoration:
                              InputDecoration(labelText: s(T.assistantToken)),
                          onChanged: (_) => setState(() {})),
                      const SizedBox(height: 16),
                      FilledButton(
                          onPressed: _token.text.trim().length >= 32
                              ? () => setState(() => _consent = true)
                              : null,
                          child: Text(s(T.assistantAgree))),
                      TextButton(
                          onPressed: () => Navigator.of(context).pop(),
                          child: Text(s(T.assistantDecline))),
                    ],
                  )))
        else ...[
          Expanded(
              child: ListView(
                  controller: _scroll,
                  padding: const EdgeInsets.all(16),
                  children: [
                if (_turns.isEmpty)
                  for (final key in [
                    T.assistantAppQuestion,
                    T.assistantObservationsQuestion,
                    T.assistantAdhdQuestion
                  ])
                    Padding(
                        padding: const EdgeInsets.only(bottom: 8),
                        child: OutlinedButton(
                            onPressed: _busy ? null : () => _send(s(key)),
                            child: Text(s(key)))),
                for (var i = 0; i < _turns.length; i++)
                  Card(
                      color: _turns[i].role == 'user'
                          ? SanketColors.mint
                          : Colors.white,
                      child: Padding(
                          padding: const EdgeInsets.all(14),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                  s(_turns[i].role == 'user'
                                      ? T.assistantYou
                                      : T.assistant),
                                  style: const TextStyle(
                                      fontWeight: FontWeight.bold)),
                              const SizedBox(height: 6),
                              SelectableText(_turns[i].text),
                              if (_replies[i]?.status ==
                                  'insufficient_evidence')
                                Text(s(T.assistantNoEvidence)),
                              if (_replies[i]?.sources.isNotEmpty == true) ...[
                                const Divider(),
                                Text(s(T.assistantSources)),
                                for (final source in _replies[i]!.sources)
                                  TextButton(
                                      onPressed: () => _open(source),
                                      child: Text(
                                          '${source.publisher}: ${source.title}')),
                                if (_replies[i]!
                                    .sources
                                    .any((source) => source.publisher == 'CDC'))
                                  Text(s(T.assistantAttribution)),
                              ],
                            ],
                          ))),
                if (_busy)
                  Semantics(
                      liveRegion: true,
                      child: Row(children: [
                        const SizedBox(
                            width: 20,
                            height: 20,
                            child: CircularProgressIndicator(strokeWidth: 2)),
                        const SizedBox(width: 12),
                        Expanded(child: Text(s(T.assistantThinking))),
                      ])),
                if (_error != null)
                  Semantics(
                      liveRegion: true,
                      child: Column(children: [
                        Text(s(errorKey)),
                        if (_error!.requestId != null)
                          Text(s(
                              T.assistantRequestId, {'id': _error!.requestId})),
                        TextButton(
                            onPressed: _busy
                                ? null
                                : () => _send(_failed!, retry: true),
                            child: Text(s(T.tryAgain))),
                      ])),
              ])),
          Padding(
              padding: const EdgeInsets.all(12),
              child: Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
                Expanded(
                    child: TextField(
                        controller: _input,
                        minLines: 1,
                        maxLines: 4,
                        maxLength: 2000,
                        enabled: !_busy && _failed == null,
                        decoration:
                            InputDecoration(labelText: s(T.assistantQuestion)),
                        onChanged: (_) => setState(() {}))),
                IconButton(
                    onPressed:
                        _busy || _failed != null || _input.text.trim().isEmpty
                            ? null
                            : () => _send(_input.text),
                    tooltip: s(T.assistantSend),
                    icon: const Icon(Icons.send_rounded)),
              ])),
        ],
      ])),
    );
  }
}
