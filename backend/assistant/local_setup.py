"""Prepare ignored local HTTPS/test configuration. Never prints or uses a Gemini key.

Only integration_test/ trusts this private development CA. Production app trust
and system certificate stores are unchanged. Serve on loopback, never publicly.
"""
import ipaddress
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from .security import issue_token


def prepare():
    backend = Path(__file__).resolve().parents[1]
    directory = backend / "data" / "local-https"
    directory.mkdir(parents=True, exist_ok=True)
    root_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    server_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(timezone.utc)
    root_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Sanket local integration CA")])
    root = (x509.CertificateBuilder().subject_name(root_name).issuer_name(root_name)
        .public_key(root_key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=30))
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(root_key.public_key()), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(root_key.public_key()), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
            data_encipherment=False, key_agreement=False, key_cert_sign=True, crl_sign=True,
            encipher_only=False, decipher_only=False), critical=True).sign(root_key, hashes.SHA256()))
    certificate = (x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Sanket local backend")]))
        .issuer_name(root_name).public_key(server_key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=14))
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(server_key.public_key()), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(root_key.public_key()), critical=False)
        .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=True,
            data_encipherment=False, key_agreement=False, key_cert_sign=False, crl_sign=False,
            encipher_only=False, decipher_only=False), critical=True)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost"),
            x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
            x509.IPAddress(ipaddress.ip_address("10.0.2.2"))]), critical=False)
        .sign(root_key, hashes.SHA256()))
    ca_pem = root.public_bytes(serialization.Encoding.PEM).decode("ascii")
    (directory / "ca.pem").write_text(ca_pem, encoding="ascii")
    (directory / "server.pem").write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    (directory / "server-key.pem").write_bytes(server_key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    token, digest = issue_token()
    env_path = backend / ".env"
    if not env_path.exists():
        env_path.write_text((backend / ".env.example").read_text(encoding="utf-8"), encoding="utf-8")
    content = env_path.read_text(encoding="utf-8")
    match = re.search(r"(?m)^ACCESS_TOKEN_HASHES=(.*)$", content)
    existing = match.group(1).strip() if match else ""
    hashes_to_keep = [item for item in existing.split(",") if re.fullmatch(r"[0-9a-f]{64}", item)]
    replacement = "ACCESS_TOKEN_HASHES=" + ",".join([*hashes_to_keep, digest])
    content = re.sub(r"(?m)^ACCESS_TOKEN_HASHES=.*$", lambda _: replacement, content) if match else content + "\n" + replacement + "\n"
    env_path.write_text(content, encoding="utf-8")
    config = backend.parent / "mobile" / "sanket_mobile" / ".dart_tool" / "assistant-live.json"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(json.dumps({"ASSISTANT_BASE_URL": "https://10.0.2.2:8443",
        "ASSISTANT_TEST_CA_B64": "".join(ca_pem.splitlines()[1:-1]), "ASSISTANT_TEST_TOKEN": token}), encoding="utf-8")
    print("Local HTTPS certificate and private test configuration prepared in ignored files.")
    print("Gemini key was not printed or changed. No certificate was installed into the system trust store.")


if __name__ == "__main__":
    prepare()
