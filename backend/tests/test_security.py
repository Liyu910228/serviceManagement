from app.security import decrypt_text, encrypt_text, redact_json, redact_text


def test_encrypt_roundtrip():
    encrypted = encrypt_text("secret-value")
    assert encrypted != "secret-value"
    assert decrypt_text(encrypted) == "secret-value"


def test_redact_text_sensitive_lines():
    text = "NORMAL=value\nPASSWORD=abc123\napi_token: xyz"
    redacted = redact_text(text)
    assert "NORMAL=value" in redacted
    assert "abc123" not in redacted
    assert "xyz" not in redacted


def test_redact_json_sensitive_keys():
    value = redact_json({"password": "abc", "nested": {"apiKey": "xyz"}, "name": "ok"})
    assert value["password"] == "[REDACTED]"
    assert value["nested"]["apiKey"] == "[REDACTED]"
    assert value["name"] == "ok"

