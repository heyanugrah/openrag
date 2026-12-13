from typing import Any, Awaitable, Callable

from langchain.agents.middleware import ModelResponse, wrap_model_call, wrap_tool_call

from rag_security.pii_vault import PIITokenVault


def create_pii_middleware(vault: PIITokenVault) -> list[Any]:
    @wrap_model_call
    async def mask_model_boundary(
        request: Any,
        handler: Callable[..., Awaitable[Any]],
    ) -> Any:
        safe_request = request.override(
            messages=await vault.mask_value(request.messages),
            system_message=await vault.mask_value(request.system_message),
        )
        response = await handler(safe_request)
        if isinstance(response, ModelResponse):
            return ModelResponse(
                result=await vault.mask_value(response.result),
                structured_response=await vault.mask_value(response.structured_response),
            )
        return await vault.mask_value(response)

    @wrap_tool_call
    async def protect_tool_boundary(
        request: Any,
        handler: Callable[..., Awaitable[Any]],
    ) -> Any:
        tool_call = request.tool_call
        if isinstance(tool_call, dict) and "args" in tool_call:
            safe_call = {
                **tool_call,
                "args": await vault.restore_value(tool_call["args"]),
            }
            request = request.override(tool_call=safe_call)

        response = await handler(request)
        return await vault.mask_value(response)

    return [mask_model_boundary, protect_tool_boundary]
