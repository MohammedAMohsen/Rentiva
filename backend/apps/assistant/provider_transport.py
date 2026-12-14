"""Single HTTPS request subprocess, bounded by the caller's wall-clock timeout."""

import http.client
import json
import sys
from contextlib import closing

ENDPOINTS = {
    "claude": ("api.anthropic.com", "/v1/messages", {"anthropic-version": "2026-10-21"}),
    "groq": ("api.groq.com", "/openai/v1/chat/completions", {}),
}
MAX_RESPONSE_BYTES = 64 * 1024
MAX_ENVELOPE_BYTES = 18 * 1024


def main():
    envelope = json.loads(sys.stdin.buffer.read(MAX_ENVELOPE_BYTES + 1))
    host, path, provider_headers = ENDPOINTS[envelope["provider"]]
    with closing(http.client.HTTPSConnection(host, timeout=envelope["timeout"])) as connection:
        connection.request(
            "POST",
            path,
            envelope["body"].encode(),
            headers={
                "Authorization": f"Bearer {envelope['key']}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                **provider_headers,
            },
        )
        response = connection.getresponse()
        if response.status != 200:
            print(json.dumps({"status": response.status}))
            return
        body = response.read(MAX_RESPONSE_BYTES + 1)
        if len(body) > MAX_RESPONSE_BYTES:
            sys.exit(3)
    print(json.dumps({"status": 200, "response": json.loads(body)}))


if __name__ == "__main__":
    main()
