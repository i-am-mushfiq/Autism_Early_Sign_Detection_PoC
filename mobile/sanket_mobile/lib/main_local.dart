// Opt-in USB phone-testing entry point. No Gemini key or caregiver token is
// included in its build configuration. Production main.dart is unchanged.
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';

import 'main.dart' as app;

class _LocalCertificateTrust extends HttpOverrides {
  _LocalCertificateTrust(this.pem);
  final String pem;

  @override
  HttpClient createHttpClient(SecurityContext? context) =>
      super.createHttpClient(SecurityContext(withTrustedRoots: true)
        ..setTrustedCertificatesBytes(utf8.encode(pem)));
}

void main() {
  const enabled = bool.fromEnvironment('SANKET_LOCAL_PHONE');
  const certificate = String.fromEnvironment('ASSISTANT_LOCAL_CA_B64');
  const endpoint = String.fromEnvironment('ASSISTANT_BASE_URL');
  final uri = Uri.tryParse(endpoint);
  if (!kDebugMode ||
      !enabled ||
      certificate.isEmpty ||
      uri == null ||
      uri.scheme != 'https' ||
      !{'127.0.0.1', 'localhost'}.contains(uri.host) ||
      uri.userInfo.isNotEmpty ||
      uri.hasQuery ||
      uri.hasFragment) {
    throw StateError(
        'Local phone testing requires an explicit debug build, localhost HTTPS and the local public CA.');
  }
  final pem = '-----BEGIN CERTIFICATE-----\n'
      '${RegExp(r".{1,64}").allMatches(certificate).map((m) => m.group(0)).join("\n")}\n'
      '-----END CERTIFICATE-----\n';
  HttpOverrides.global = _LocalCertificateTrust(pem);
  app.main();
}
