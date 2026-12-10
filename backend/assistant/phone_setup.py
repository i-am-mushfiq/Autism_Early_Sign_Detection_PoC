"""Prepare non-secret APK configuration and a separate private caregiver token file.

Uses existing local HTTPS setup and enrolled test token; never packages a Gemini
key or caregiver credential into the phone APK.
"""
import json
from pathlib import Path


def prepare():
    backend = Path(__file__).resolve().parents[1]
    mobile = backend.parent / "mobile" / "sanket_mobile"
    ca_path = backend / "data" / "local-https" / "ca.pem"
    enrolled = mobile / ".dart_tool" / "assistant-live.json"
    if not ca_path.is_file() or not enrolled.is_file():
        raise SystemExit("Run assistant.local_setup first and restart the local backend.")
    ca = "".join(ca_path.read_text(encoding="ascii").splitlines()[1:-1])
    config = {"SANKET_LOCAL_PHONE": "true", "ASSISTANT_BASE_URL": "https://127.0.0.1:8443",
              "ASSISTANT_LOCAL_CA_B64": ca}
    (mobile / ".dart_tool" / "assistant-phone.json").write_text(json.dumps(config), encoding="utf-8")
    private = backend / "data" / "phone-caregiver-token.txt"
    private.write_text(json.loads(enrolled.read_text(encoding="utf-8"))["ASSISTANT_TEST_TOKEN"], encoding="utf-8")
    print("Phone APK configuration prepared with public CA and localhost URL only.")
    print("Caregiver access token is separate: backend/data/phone-caregiver-token.txt (ignored by Git).")


if __name__ == "__main__":
    prepare()
