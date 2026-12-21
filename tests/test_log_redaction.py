import logging
import sys

from app.security.redaction import LogRedactionFilter


class _Url:
    def __init__(self, value: str) -> None:
        self.value = value

    def __str__(self) -> str:
        return self.value


def _record(msg, args=(), exc_info=None) -> logging.LogRecord:
    return logging.LogRecord("t", logging.INFO, __file__, 1, msg, args, exc_info)


def test_redacts_keys_in_non_string_arguments():
    record = _record(
        "HTTP Request: %s %s",
        (
            "POST",
            _Url("https://mainnet.helius-rpc.com/?api-key=abcdef123456"),
        ),
    )
    LogRedactionFilter().filter(record)
    assert "abcdef123456" not in record.getMessage()


def test_redacts_keys_in_url_path():
    record = _record("probe https://solana-mainnet.g.alchemy.com/v2/AbCdEfGhIjKlMnOpQrSt failed")
    LogRedactionFilter().filter(record)
    assert "AbCdEfGhIjKlMnOpQrSt" not in record.getMessage()


def test_redacts_keys_in_tracebacks():
    try:
        raise RuntimeError("bad url https://x.test/?api-key=abcdef123456")
    except RuntimeError:
        record = _record("boom", exc_info=sys.exc_info())
    LogRedactionFilter().filter(record)
    assert "abcdef123456" not in logging.Formatter().format(record)
