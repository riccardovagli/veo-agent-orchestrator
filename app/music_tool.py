import asyncio
from typing import Literal

from app.backend_errors import BackendAgentError


def register_music_tools(mcp, call_backend):
    async def invoke(project_id, user_id, project_context_token, **fields):
        try:
            return await asyncio.to_thread(
                call_backend, '/agent/project-music',
                {'project_id': project_id, 'user_id': user_id,
                 'project_context_token': project_context_token, **fields},
                user_id=user_id, project_context_token=project_context_token,
            )
        except BackendAgentError as error:
            return error.result()

    @mcp.tool()
    async def generate_project_music(
        project_id: str, user_id: str, project_context_token: str, request_id: str,
        title: str, prompt: str,
        model: Literal['lyria-3-clip-preview', 'lyria-3-pro-preview', 'music_v2_5'] = 'lyria-3-clip-preview',
        duration_seconds: int | None = None, instrumental: bool | None = None,
    ) -> dict:
        """Queue one piece of music from an English prompt. For Eleven Music v2.5 use music_v2_5, with duration_seconds and instrumental if specified.
        Return the receipt immediately. Do not retry on uncertain submission or poll in this turn.
        """
        return await invoke(project_id, user_id, project_context_token, operation='generate',
                            music={'request_id': request_id, 'title': title, 'prompt': prompt, 'model': model,
                                   'duration_seconds': duration_seconds, 'instrumental': instrumental})

    @mcp.tool()
    async def list_project_music(project_id: str, user_id: str, project_context_token: str) -> dict:
        """List the current project's music, including generation status and IDs."""
        return await invoke(project_id, user_id, project_context_token, operation='list')

    @mcp.tool()
    async def delete_project_music(
        project_id: str, user_id: str, project_context_token: str, music_id: str,
    ) -> dict:
        """Delete a previously verified track only when the user explicitly requests deletion."""
        return await invoke(project_id, user_id, project_context_token, operation='delete', music_id=music_id)

# framebutcher-eleven-music-1
