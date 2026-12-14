"""Claude Messages adapter for the Rentiva catalog."""

from django.conf import settings

from .adapter import AdapterFailure
from .catalog_completion import (
    CLASSIFY,
    MAX_OUTPUT_TOKENS,
    SELECT,
    classify_schema,
    decode_choice,
    request_data,
    select_schema,
)
from .provider_http import post_json

MODEL = "claude-haiku-5-5"


def request_payload(context, results, number):
    return {
        "model": MODEL,
        "max_tokens": MAX_OUTPUT_TOKENS,
        "system": CLASSIFY if number == 1 else SELECT,
        "messages": [{
            "role": "user",
            "content": request_data(context, results),
        }],
        "output_config": {
            "effort": "low",
            "format": {
                "type": "json_schema",
                "schema": classify_schema if number == 1 else select_schema,
            },
        },
    }


def post_messages(payload, timeout):
    return post_json("claude", settings.ANTHROPIC_API_KEY, payload, timeout)


def usage_of(response):
    usage = response.get("usage")
    if not isinstance(usage, dict):
        return None
    if usage.get("cache_creation_input_tokens", 0) or usage.get("cache_read_input_tokens", 0):
        return None
    counts = [usage.get("input_tokens"), usage.get("output_tokens")]
    if not all(type(count) is int and count >= 0 for count in counts):
        return None
    return {
        "authority": "claude",
        "input_tokens": counts[0],
        "output_tokens": counts[1],
    }


def complete(context, results, number, timeout):
    response = post_messages(request_payload(context, results, number), timeout)
    if not isinstance(response, dict):
        raise AdapterFailure("invalid_output")
    usage = usage_of(response)
    if response.get("stop_reason") == "refusal":
        return {"refused": True}, usage
    if response.get("stop_reason") != "end_turn":
        return {"failure": "invalid_output"}, usage
    blocks = response.get("content")
    if not isinstance(blocks, list):
        return {"failure": "invalid_output"}, usage
    texts = [block.get("text") for block in blocks
             if isinstance(block, dict) and block.get("type") == "text"]
    if len(texts) != 1 or not isinstance(texts[0], str):
        return {"failure": "invalid_output"}, usage
    return decode_choice(texts[0], context, results, number), usage
