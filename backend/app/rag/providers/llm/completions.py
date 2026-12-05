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


def request_plan(
    endpoint: JsonEndpoint, model: str, instructions: str, data: str, response_format: dict,
    *, token_options: dict[str, str | int] | None = None,
) -> str:
    choice = request_completion(endpoint, model, [
        {"role": "system", "content": instructions},
        {"role": "user", "content": data},
    ], {
        "response_format": response_format,
        **(token_options if token_options is not None else {"max_tokens": 128}),
    })
    return plan_content(choice)
