from app.rag.providers.http import JsonEndpoint


MAX_RESPONSE_BYTES = 32 * 1024


def request_completion(
    endpoint: JsonEndpoint, model: str, messages: list[dict], options: dict,
) -> dict:
    result = endpoint.post("/chat/completions", {
        "model": model,
        "messages": list(messages),
        "temperature": 0,
        "stream": False,
        **options,
    }, max_bytes=MAX_RESPONSE_BYTES)
    choice, = result["choices"]
    return choice


def plan_content(choice: dict) -> str:
    message = choice["message"]
    content = message["content"]
    if choice["finish_reason"] != "stop" or message.get("tool_calls") or not isinstance(content, str):
        raise ValueError("Provider did not return a complete answer plan")
    return content
