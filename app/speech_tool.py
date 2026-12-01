import asyncio
from typing import Literal

from app.backend_errors import BackendAgentError


def register_speech_tool(mcp, call_backend):
    @mcp.tool()
    async def project_speech(project_id: str, user_id: str, project_context_token: str,
                             operation: Literal['list', 'save_voice', 'synthesize', 'delete', 'rename'],
                             character: str | None = None, voice: str | None = None,
                             text: str | None = None, tone: str | None = None,
                             audio_id: str | None = None, name: str | None = None,
                             provider: Literal["gemini", "elevenlabs"] | None = None) -> dict:
        """List Italian voices, cast assignments and WAV audio IDs. Save or synthesize only when requested.
        Set name to the requested or descriptive title. For rename pass the verified audio_id and name.
        For Eleven v4 direct use provider=elevenlabs and a voice_id from eleven_voices as voice.
        If unspecified during synthesis, use the character's saved provider.
        Clone creation from files is in Audio del progetto. For expressive Eleven delivery use audio tags in text.
        For synthesis use exact text and a separate tone (style direction), never include it in text.
        Omit voice and tone to use the saved ones. Delete only a verified audio_id on explicit request.
        The returned audio ID can be used in a Seedance 2.0 scene clip's reference_audio_ids.
        """
        try:
            return await asyncio.to_thread(call_backend, '/agent/project-speech', {
                'project_id': project_id, 'user_id': user_id, 'project_context_token': project_context_token,
                'operation': operation, 'character': character, 'voice': voice, 'text': text, 'tone': tone, 'audio_id': audio_id, 'name': name, 'provider': provider,
            }, user_id=user_id, project_context_token=project_context_token)
        except BackendAgentError as error:
            return error.result()

# framebutcher-audio-progetto-v1

# framebutcher-eleven-v4
