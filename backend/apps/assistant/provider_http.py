"""Bound the complete HTTPS request, including DNS and TLS."""

import json
import os
import subprocess
import sys
from pathlib import Path

from .adapter import AdapterFailure

MAX_INPUT_BYTES = 6000


def post_json(provider, key, payload, timeout):
    body = json.dumps(payload, ensure_ascii=False)
    if len(body.encode()) > MAX_INPUT_BYTES:
        raise AdapterFailure("input_limit")
    # The child handles DNS, TLS, and the full request under one killable deadline.
    # The key goes through its private input pipe and is absent from the command line.
    envelope = json.dumps({
        "provider": provider, "body": body, "key": key, "timeout": timeout,
    }, ensure_ascii=False).encode()
    trust = {
        name: os.environ[name]
        for name in ("SSL_CERT_FILE", "SSL_CERT_DIR")
        if name in os.environ
    }
    try:
        completed = subprocess.run(
            [sys.executable, "-I", str(Path(__file__).with_name("provider_transport.py"))],
            input=envelope,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=trust,
            timeout=timeout,
            check=True,
        )
        packet = json.loads(completed.stdout)
    except subprocess.TimeoutExpired:
        raise AdapterFailure("timeout") from None
    except subprocess.CalledProcessError as error:
        code = "output_limit" if error.returncode == 3 else "provider_unavailable"
        raise AdapterFailure(code) from None
    except (OSError, UnicodeError, ValueError, RecursionError):
        raise AdapterFailure("provider_unavailable") from None
    if packet["status"] != 200:
        code = "assistant_busy" if packet["status"] == 429 else "provider_unavailable"
        raise AdapterFailure(code)
    return packet["response"]
