
"""OpenAI-compatible streaming AI client for local llama-server.exe.

Supports:
- Normal streaming chat completions
- OpenAI-compatible function/tool calling
- Multiple tool calls in one response
- Streaming tool-call argument reconstruction
- Usage and finish_reason extraction
- Cooperative cancellation
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable

import requests

from localforge.core.config import AIConfig


class AIClientError(RuntimeError):
    """Raised when the local llama-server API fails or is unreachable."""


@dataclass
class AIResponse:
    content: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    model: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    finish_reason: str | None = None


class LocalAIClient:
    """Streams chat completions from llama-server.exe."""

    def __init__(
        self,
        config: AIConfig,
        base_url: str | None = None,
    ) -> None:
        self.config = config

        configured_url = base_url or config.api_url

        if not configured_url:
            configured_url = f"http://127.0.0.1:{config.server_port}"

        self._base_url = configured_url.rstrip("/")

    @staticmethod
    def _parse_tool_arguments(raw_arguments: str) -> dict[str, Any] | None:
        """Parse tool arguments without silently accepting invalid JSON."""
        try:
            parsed = json.loads(raw_arguments)
            if isinstance(parsed, dict):
                return parsed
        except (json.JSONDecodeError, TypeError):
            pass

        return None

    def chat_stream(
        self,
        messages: list[dict[str, Any]],
        on_token: Callable[[str], None] | None = None,
        should_stop: Callable[[], bool] | None = None,
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
    ) -> AIResponse:
        """
        Send a streaming chat completion request.

        Existing calls remain compatible:

            client.chat_stream(messages, on_token, should_stop)

        Tool calling:

            client.chat_stream(
                messages,
                on_token,
                should_stop,
                tools=tool_definitions,
                tool_choice="auto",
            )

        Returned tool_calls use the OpenAI message structure.
        Each call also includes parsed_arguments when valid.
        """

        url = f"{self._base_url}/v1/chat/completions"

        model_name = self.config.model_name or "local-gguf"

        payload: dict[str, Any] = {
            "model": model_name,
            "messages": messages,
            "temperature": self.config.temperature,
            "max_tokens": self.config.max_tokens,
            "stream": True,
        }

        if tools:
            payload["tools"] = tools

            if tool_choice is not None:
                payload["tool_choice"] = tool_choice

        headers = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }

        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"

        text_chunks: list[str] = []

        # Tool calls are accumulated by their streaming index.
        accumulated_tool_calls: dict[int, dict[str, Any]] = {}

        prompt_tokens = 0
        completion_tokens = 0
        total_tokens = 0

        model_used = model_name
        finish_reason: str | None = None

        cancelled = False

        try:
            with requests.post(
                url,
                json=payload,
                headers=headers,
                stream=True,
                timeout=(10, self.config.timeout_seconds),
            ) as response:

                if response.status_code != 200:
                    response.encoding = "utf-8"

                    try:
                        error_body = response.text[:1000]
                    except Exception:
                        error_body = "Sunucudan hata ayrıntısı alınamadı."

                    raise AIClientError(
                        f"llama-server HTTP {response.status_code}: "
                        f"{error_body}"
                    )

                response.encoding = "utf-8"

                for raw_line in response.iter_lines(
                    decode_unicode=True
                ):
                    if should_stop and should_stop():
                        cancelled = True
                        break

                    if not raw_line:
                        continue

                    line = raw_line.strip()

                    if not line.startswith("data:"):
                        continue

                    data_str = line[5:].strip()

                    if data_str == "[DONE]":
                        break

                    try:
                        data = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue

                    if not isinstance(data, dict):
                        continue

                    # Model information.
                    received_model = data.get("model")

                    if received_model:
                        model_used = str(received_model)

                    # Token usage.
                    usage = data.get("usage") or {}

                    if isinstance(usage, dict):
                        prompt_tokens = int(
                            usage.get(
                                "prompt_tokens",
                                prompt_tokens,
                            ) or 0
                        )

                        completion_tokens = int(
                            usage.get(
                                "completion_tokens",
                                completion_tokens,
                            ) or 0
                        )

                        total_tokens = int(
                            usage.get(
                                "total_tokens",
                                total_tokens,
                            ) or 0
                        )

                    # Server-side API errors.
                    if data.get("error"):
                        error = data["error"]

                        if isinstance(error, dict):
                            error_message = error.get(
                                "message",
                                str(error),
                            )
                        else:
                            error_message = str(error)

                        raise AIClientError(
                            f"llama-server API hatası: {error_message}"
                        )

                    choices = data.get("choices") or []

                    if not choices:
                        continue

                    choice = choices[0]

                    if not isinstance(choice, dict):
                        continue

                    delta = choice.get("delta") or {}

                    if not isinstance(delta, dict):
                        continue

                    # Normal text streaming.
                    token = delta.get("content")

                    if isinstance(token, str) and token:
                        text_chunks.append(token)

                        if on_token:
                            on_token(token)

                    # Streaming tool-call fragments.
                    incoming_tool_calls = delta.get("tool_calls") or []

                    for incoming in incoming_tool_calls:
                        if not isinstance(incoming, dict):
                            continue

                        index = incoming.get("index")

                        if index is None:
                            index = len(accumulated_tool_calls)

                        try:
                            index = int(index)
                        except (ValueError, TypeError):
                            continue

                        if index not in accumulated_tool_calls:
                            accumulated_tool_calls[index] = {
                                "id": "",
                                "type": "function",
                                "function": {
                                    "name": "",
                                    "arguments": "",
                                },
                            }

                        current = accumulated_tool_calls[index]

                        # Tool call ID may arrive in the first fragment.
                        incoming_id = incoming.get("id")

                        if incoming_id:
                            current["id"] = str(incoming_id)

                        incoming_type = incoming.get("type")

                        if incoming_type:
                            current["type"] = str(incoming_type)

                        function = incoming.get("function") or {}

                        if not isinstance(function, dict):
                            continue

                        function_name = function.get("name")

                        if function_name:
                            current["function"]["name"] += str(
                                function_name
                            )

                        arguments = function.get("arguments")

                        if isinstance(arguments, str):
                            current["function"]["arguments"] += arguments

                        elif isinstance(arguments, dict):
                            # Some nonstandard servers send an object
                            # instead of the OpenAI string representation.
                            current["function"]["arguments"] += json.dumps(
                                arguments,
                                ensure_ascii=False,
                            )

                    # finish_reason is normally present on the final
                    # choice chunk.
                    received_finish_reason = choice.get("finish_reason")

                    if received_finish_reason is not None:
                        finish_reason = str(received_finish_reason)

        except AIClientError:
            raise

        except requests.ConnectionError as exc:
            raise AIClientError(
                f"llama-server bağlantısı kurulamadı ({self._base_url}). "
                "Lütfen önce bir GGUF model yükleyin."
            ) from exc

        except requests.Timeout as exc:
            raise AIClientError(
                "llama-server yanıt süresi zaman aşımına uğradı."
            ) from exc

        except requests.RequestException as exc:
            raise AIClientError(
                f"API hatası: {exc}"
            ) from exc

        except (ValueError, TypeError) as exc:
            raise AIClientError(
                f"Sunucu yanıtı işlenemedi: {exc}"
            ) from exc

        # Build final tool-call list in original index order.
        final_tool_calls: list[dict[str, Any]] = []

        for index in sorted(accumulated_tool_calls):
            call = accumulated_tool_calls[index]

            raw_arguments = call["function"]["arguments"]

            parsed_arguments = self._parse_tool_arguments(
                raw_arguments
            )

            final_tool_calls.append(
                {
                    "id": call["id"],
                    "type": call["type"],
                    "function": {
                        "name": call["function"]["name"],
                        "arguments": raw_arguments,
                    },
                    "parsed_arguments": parsed_arguments,
                }
            )

        full_text = "".join(text_chunks)

        # Estimate token usage only if the server did not provide it.
        if completion_tokens == 0 and (full_text or final_tool_calls):
            estimated_content = full_text + "".join(
                call["function"]["arguments"]
                for call in final_tool_calls
            )

            completion_tokens = max(
                1,
                len(estimated_content) // 4,
            )

        if total_tokens == 0:
            total_tokens = prompt_tokens + completion_tokens

        return AIResponse(
            content=full_text,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            model=model_used,
            tool_calls=final_tool_calls,
            finish_reason=finish_reason,
        )
