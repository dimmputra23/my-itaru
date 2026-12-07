import socket

from core_api.webhook_worker import public_addresses, signature


def test_webhook_signatures_use_sha256_hmac() -> None:
    assert signature("secret", b"payload") == (
        "sha256=b82fcb791acec57859b989b430a826488ce2e479fdf92326bd0a2e8375a42ba4"
    )


def test_webhook_targets_require_public_dns_results(monkeypatch) -> None:
    public = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))
    private = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))
    monkeypatch.setattr("socket.getaddrinfo", lambda *_args, **_kwargs: [public])
    assert public_addresses("hooks.example.test", 443)
    monkeypatch.setattr("socket.getaddrinfo", lambda *_args, **_kwargs: [public, private])
    assert not public_addresses("hooks.example.test", 443)
