def scrub_assistant_event(event, hint):
    request = event.get("request", {})
    if "/assistant/" in request.get("url", ""):
        # Exception tooling must not retain task bodies, cookies, tool output or local variables.
        event["request"] = {"method": request.get("method"), "url": "/api/v1/assistant/"}
        event.pop("breadcrumbs", None)
        event.pop("extra", None)
        event.pop("user", None)
        if "exception" in event:
            event["exception"] = {
                "values": [
                    {
                        "type": value.get("type", "AssistantError"),
                        "value": "Assistant request failed",
                    }
                    for value in event["exception"].get("values", [])
                ]
            }
    return event
