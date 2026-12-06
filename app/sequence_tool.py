# framebutcher: seedance-2.0-v1
# framebutcher: native-video-resolution-v1
from app.flora_catalog import MODELS as FLORA_MODELS, duration_limits as flora_limits
from app.video_resolution import resolve_resolution
"""One complete sequence plan per submission; no generation or waiting in MCP."""
import json
import re

from typing import Literal
from typing_extensions import TypedDict


_INTERNAL_ASSET_REFERENCE = re.compile(
    r'(?<![0-9a-z])[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}(?![0-9a-z])'
    r'|[·•]\s*asset\s*#?\d+\b',
    re.IGNORECASE,
)


def explicitly_requests_h3_lite(instruction):
    # Match a positive request. Comparisons and mentions alone are ambiguous.
    return re.search(
        r"\b(?:con|usando|usa|utilizza|using|use|with)\s+"
        r"(?:il modello\s+)?(?:minimax[\s-]+)?h3[\s-]+lite\b",
        instruction, flags=re.IGNORECASE,
    ) is not None


class SceneClip(TypedDict, total=False):
    reference_video_job_ids: list[str]
    middle_frame_asset_id: str
    flora_options: dict[str, str | int | float | bool]
    reference_audio_ids: list[str]
    render_resolution: str
    video_model: str
    instruction: str
    duration: int
    first_frame_asset_id: str
    last_frame_asset_id: str
    reference_asset_ids: list[str]
    join: Literal['cut', 'continuous', 'continuous_from_previous']
    first_frame_from_previous: bool


class ClipPromptEdit(TypedDict):
    clip_number: int
    new_prompt: str


def register_sequence_tool(mcp,validate_graph_request,call_backend_agent_endpoint):
    def sequence_call(endpoint,project_id,user_id,token,payload):
        error=validate_graph_request(project_id,user_id,token)
        if error:
            return {'error':str(error)}
        try:
            return call_backend_agent_endpoint(endpoint,{'project_id':project_id,**payload},
                                               user_id=user_id,project_context_token=token)
        except Exception as error:
            from app.backend_errors import BackendAgentError
            if isinstance(error,BackendAgentError):
                return error.result()
            return {'error':'Esito della richiesta non confermato.', 'uncertain':True}

    @mcp.tool()
    async def validate_video_plan(project_id: str, user_id: str, project_context_token: str,
                                  plan: dict) -> str:
        """Check the exact proposed video plan without starting generation.
        Pass backend plan fields: original_instruction, resolution, aspect_ratio,
        segments (each with instruction, duration, video_model and media fields).
        For scenes include scene=true and total_duration. For ordered-frame plans
        include frame_asset_ids and open_ending when applicable. Return compatible
        whole-plan alternatives when the requested combination fails.
        """
        scoped_plan = {key: value for key, value in plan.items() if key != 'project_id'}
        return json.dumps(sequence_call('/agent/validate-sequence-plan', project_id, user_id,
                                        project_context_token, scoped_plan), ensure_ascii=False)

    @mcp.tool()
    async def inspect_omni_sequence(project_id:str,user_id:str,project_context_token:str,
                                    job_id:str | None=None, capabilities_only:bool=False,
                                    recover_replicate_clip_number:int | None=None) -> str:
        """List sequences, inspect one by job ID, or read current OMNI clip duration limits.
        To plan a new scene, use capabilities_only=True without a job ID.
        To recover an existing Replicate result after worker interruption, pass the
        scene job_id and recover_replicate_clip_number. This does not render a new clip.
        For retry status, use next_retry or follow retry_job_id to the latest
        attempt. Report every requested clip: included_in_retry=true means it
        was scheduled in that attempt (see status for its outcome); false
        means the existing clip was reused. If retry_job_id is absent, the
        original job alone does not confirm a newer attempt. This is read-only.
        """
        if recover_replicate_clip_number is not None:
            if not job_id or capabilities_only:
                return json.dumps({'error':'Indica il job della scena e la clip da recuperare.'})
            return json.dumps(sequence_call('/agent/recover-replicate-clip',project_id,user_id,
                                            project_context_token,{'job_id':job_id,
                                            'clip_number':recover_replicate_clip_number}),ensure_ascii=False)
        return json.dumps(sequence_call('/agent/sequence-jobs',project_id,user_id,
                                        project_context_token,
                                        {'job_id':job_id,'capabilities_only':capabilities_only}),ensure_ascii=False)

    @mcp.tool()
    async def revise_omni_sequence(project_id:str,user_id:str,project_context_token:str,
                                   job_id:str, prompts:dict[str,object] | None=None,
                                   clip_prompts:list[ClipPromptEdit] | None=None,
                                   frames:dict[str,str] | None=None,
                                   replacements:dict[str,str] | None=None,
                                   retry_clip_number:int | None=None,
                                   replacement_clip_number:int | None=None,
                                   replacement_video_job_id:str | None=None) -> str:
        """Revise an identified sequence. Keys are one-based clip/frame numbers as strings.
        For multiple clips use clip_prompts as a list of items, each with
        clip_number and new_prompt. Omit prompts and any single-clip arguments
        when using clip_prompts.
        To mount one completed clip, pass job_id (destination sequence),
        replacement_clip_number (one-based position), and replacement_video_job_id
        (source video job ID). Omit all other revision arguments.
        Pass a flat map for prompts, e.g. {"2": "Nuovo prompt della clip 2"}.
        Use only clip numbers as keys. Frames supplies verified new image UUIDs for
        boundaries, replacements supplies completed video job IDs.
        For a request to mount an already completed clip, supply only job_id
        and replacements (e.g. {"2": "completed standalone video job ID"}).
        Omit prompts, clip_prompts, frames and retry_clip_number for assembly.
        This reuses the other clips and creates a new revision without rendering clips. For stopped plans
        supply prompts for the failed clips. Unchanged clips are reused by the backend.
        For a stopped sequence, retry one failed clip with retry_clip_number and job_id.
        Omit prompts, frames and replacements to reuse the saved clip plan.
        """
        if replacement_clip_number is not None or replacement_video_job_id is not None:
            if (type(replacement_clip_number) is not int or not 1 <= replacement_clip_number <= 13
                    or not isinstance(replacement_video_job_id, str)
                    or not replacement_video_job_id.strip()
                    or any(value is not None for value in
                           (prompts, clip_prompts, frames, replacements, retry_clip_number))):
                return json.dumps({
                    'error': 'Per montare la clip indica solo la posizione e il job ID del video pronto.',
                    'submitted': False,
                }, ensure_ascii=False)
            replacements = {str(replacement_clip_number): replacement_video_job_id.strip()}
        if retry_clip_number is not None:
            if (type(retry_clip_number) is not int or not 1 <= retry_clip_number <= 13
                    or prompts or frames or replacements):
                return json.dumps({'error':'Indica solo il numero della clip da riprovare.',
                                   'submitted':False},ensure_ascii=False)
            result=sequence_call('/agent/revise-sequence',project_id,user_id,project_context_token,
                                 {'job_id':job_id,'revision':{'retry_clip_number':retry_clip_number}})
            if 'error' in result:
                return json.dumps(result,ensure_ascii=False)
            if not result.get('jobId') or result.get('status')=='UNKNOWN':
                return json.dumps({'error':'Retry non confermato.','uncertain':True,
                                   'job_id':result.get('jobId')},ensure_ascii=False)
            return json.dumps({'action':'omni_video_started',
                               'generation_type':'scene' if result.get('scene') else 'sequence',
                               'job_id':result['jobId'],'node_id':result.get('nodeId'),
                               'status':result.get('status','PROCESSING'),
                               'message':'Rigenerazione selettiva avviata.'},ensure_ascii=False)
        if prompts is not None and 'prompts' in prompts and prompts.keys() <= {'prompts', 'count'}:
            nested = prompts['prompts']
            if isinstance(nested, str):
                try:
                    nested = json.loads(nested)
                except ValueError:
                    nested = None
            count = prompts.get('count')
            if isinstance(nested, dict) and (
                'count' not in prompts or type(count) in (int, str) and str(count) == str(len(nested))
            ):
                prompts = nested
        for field, mapping in (('prompts', prompts), ('frames', frames), ('replacements', replacements)):
            if mapping is not None and any(
                not key.isascii() or not key.isdecimal() or key.startswith('0')
                or not isinstance(value, str) or not value.strip()
                for key, value in mapping.items()
            ):
                return json.dumps({
                    'error': f'{field}: usa una mappa piatta con numeri da 1 e valori testuali.',
                    'submitted': False,
                }, ensure_ascii=False)
        if clip_prompts is not None:
            if not clip_prompts or prompts:
                return json.dumps({
                    'error': 'Indica un elenco di clip, senza altri argomenti per i prompt.',
                    'submitted': False,
                }, ensure_ascii=False)
            prompts = {}
            for edit in clip_prompts:
                number = edit['clip_number']
                prompt = edit['new_prompt']
                if type(number) is not int or number < 1 or str(number) in prompts or not prompt.strip():
                    return json.dumps({
                        'error': 'Ogni clip deve avere un numero univoco da 1 e un prompt non vuoto.',
                        'submitted': False,
                    }, ensure_ascii=False)
                prompts[str(number)] = prompt
        result=sequence_call('/agent/revise-sequence',project_id,user_id,project_context_token,
                             {'job_id':job_id,'revision':{'prompts':prompts or {},
                                                         'frames':frames or {},
                                                         'replacements':replacements or {}}})
        if 'error' in result:
            return json.dumps(result,ensure_ascii=False)
        if not result.get('jobId') or result.get('status')=='UNKNOWN':
            return json.dumps({'error':'Pianificazione del montaggio non confermata.',
                               'job_id':result.get('jobId'),'uncertain':True},ensure_ascii=False)
        return json.dumps({'action':'omni_video_started','generation_type':('scene' if result.get('scene') else 'sequence'),
                           'job_id':result['jobId'],'node_id':result.get('nodeId'),
                           'status':result.get('status','PROCESSING'),
                           'message':'Revisione avviata. Le clip confermate vengono riusate.'},ensure_ascii=False)

    @mcp.tool()
    async def start_omni_sequence(project_id:str,user_id:str,project_context_token:str,
            request_id:str,original_instruction:str,frame_asset_ids:list[str] | None=None,
            segment_instructions:list[str] | None=None,resolution:str='auto',
            aspect_ratio:str='',segment_durations:list[int | None] | None=None,
            open_ending:bool=False,scene_clips:list[SceneClip] | None=None,
            total_duration:int | None=None,
            h3_lite_source_job_id:str | None=None,
            video_model:Literal["omni", "magi-2", "wan-3.0", "seedance-2.0", "minimax-h3-max-turbo-flora", "minimax-h3-max", "minimax-h3", "minimax-h3-lite", "minimax-h3-highspeed", 't2v-minimax-h3-max-gateway', 't2v-minimax-h3-gateway', 't2v-minimax-h3-max-turbo-gateway', 't2v-hailuo-minimax', 't2v-hailuo-02-minimax', 't2v-hailuo-pro-2-3', 'i2v-minimax-h3-max-gateway', 'i2v-minimax-h3-gateway', 'i2v-minimax-h3-max-turbo-gateway', 'i2v-hailuo-minimax', 'i2v-hailuo-02-minimax', 'i2v-hailuo-pro-2-3', 'v2v-minimax-h3-gateway', 'v2v-minimax-h3-max-gateway', 'v2v-minimax-h3-max-extend-gateway', 'r2v-minimax-h3-gateway', 'r2v-minimax-h3-max-gateway', 'f2v-minimax-h3-max-gateway', 'f2v-minimax-h3-gateway', 'f2v-minimax-h3-max-turbo-gateway', 'f2v-hailuo-02-minimax', 'm2v-minimax-h3-gateway', 'm2v-minimax-h3-max-gateway', 'isv2v-minimax-h3-max-recast-gateway', 'av2v-minimax-h3-gateway', 'av2v-minimax-h3-max-gateway', 'ai2v-minimax-h3-gateway', 'ai2v-minimax-h3-max-gateway', 'a2v-minimax-h3-max-gateway'] | None=None) -> str:
        """Produce one final video from 1–13 scene clips, or 2–13 ordered-frame clips. Counts as one video job.
        For a continuous plan, supply ordered frame_asset_ids and segment_instructions.
        With open_ending=True add a final prompt for the last frame with a free ending.
        Set video_model="wan-3.0" for a Wan 3.0 ordered-frame plan (2–30 seconds).
        For a Wan scene, use scene_clips[].video_model="wan-3.0".
        Set video_model="magi-2" for a continuous ordered-frame MAGI-2 plan
        (4–30 seconds per clip, defaults to 5). In a scene or a standalone
        one-clip scene, set scene_clips[].video_model="magi-2" for each intended clip.
        It accepts text alone, first/optional last frame, or reference images.
        Legacy OMNI clip durations are 3–10 seconds or None (automatic).
        To rerender a saved scene with H3 Lite, supply h3_lite_source_job_id,
        resolution and aspect_ratio. The saved clip joins are preserved.
        For a scene, supply scene_clips and total_duration in seconds. Each clip has
        instruction and duration. Frame and reference IDs are verified project asset UUIDs.
        Consult inspect_omni_sequence(capabilities_only=True) for allowed input modes and
        limits. Set video_model only for a model explicitly requested by the user. Each clip after the first has join='cut' or join='continuous'
        with the previous last frame as its first. Supply the project resolution and
        aspect ratio (or user overrides) for the entire scene. Submit the full plan
        once and return the parent receipt. Rendering and assembly are asynchronous.
        """
        error=validate_graph_request(project_id,user_id,project_context_token)
        if error:return json.dumps({'error':str(error)},ensure_ascii=False)
        if h3_lite_source_job_id:
            if (scene_clips is not None or total_duration is not None or frame_asset_ids
                    or segment_instructions or segment_durations or open_ending):
                return json.dumps({'error':'Fornisci il job sorgente senza ricostruire il piano.'})
            saved = sequence_call('/agent/sequence-jobs', project_id, user_id, project_context_token,
                                  {'job_id':h3_lite_source_job_id, 'capabilities_only':False})
            if 'error' in saved:
                return json.dumps(saved, ensure_ascii=False)
            clips = saved.get('scene_clips')
            if not clips:
                return json.dumps({'error':'Il job sorgente non contiene un piano scene_clips.'})
            scene_clips = [{**{key: value for key, value in clip.items() if key != 'render_resolution'},
                            'video_model':'minimax-h3-lite'} for clip in clips]
            total_duration = sum(clip['duration'] for clip in scene_clips)
        if not resolution or not aspect_ratio:
            return json.dumps({'error':'Indica risoluzione e formato del progetto.'})
        if scene_clips is not None and video_model is not None:
            # An explicit clip model takes precedence over the shared default.
            scene_clips = [
                clip if clip.get('video_model') is not None else {**clip, 'video_model': video_model}
                for clip in scene_clips
            ]
        if explicitly_requests_h3_lite(original_instruction) and not any(
            clip.get('video_model') == 'minimax-h3-lite' for clip in (scene_clips or [])
        ):
            return json.dumps({
                'error': ('Hai richiesto MiniMax H3 Lite. Imposta video_model=minimax-h3-lite '
                          'nelle scene_clips interessate e verifica che il modello sia disponibile.'),
            }, ensure_ascii=False)
        if scene_clips is not None:
            # Convert the shorthand before checking frame roles or calling the backend.
            scene_clips = [
                {**clip, 'join': 'continuous', 'first_frame_from_previous': True}
                if clip.get('join') == 'continuous_from_previous' else clip
                for clip in scene_clips
            ]
            if frame_asset_ids or segment_instructions or segment_durations or open_ending:
                return json.dumps({'error':'Per la scena specifica gli input dentro ciascuna clip.'})
            for index, clip in enumerate(scene_clips):
                instruction = clip.get('instruction') or ''
                if _INTERNAL_ASSET_REFERENCE.search(instruction):
                    return json.dumps({
                        'code': 'VIDEO_PROMPT_INTERNAL_REFERENCE',
                        'error': f'Clip {index + 1}: il prompt contiene un identificativo interno. Usa nel testo il ruolo delle immagini e passa gli ID nei campi degli asset.',
                        'submitted': False,
                    }, ensure_ascii=False)
                first = clip.get('first_frame_asset_id')
                last = clip.get('last_frame_asset_id')
                refs = clip.get('reference_asset_ids')
                number = index + 1
                deferred = clip.get('first_frame_from_previous', False)
                previous_last = scene_clips[index - 1].get('last_frame_asset_id') if index else None
                if deferred and (index == 0 or clip.get('join') != 'continuous' or first or previous_last):
                    problem = f'Clip {number}: il raccordo estratto richiede frame di confine liberi.'
                elif last and not (first or deferred) and clip.get('video_model') not in ('minimax-h3-max', *FLORA_MODELS):
                    problem = f'Clip {number}: manca il primo frame per usare l’ultimo frame.'
                elif not (first or deferred) and not refs and clip.get('video_model') not in ('magi-2', 'wan-3.0', 'seedance-2.0', 'minimax-h3-max', *FLORA_MODELS) and clip.get('video_model') != 'minimax-h3-max':
                    problem = f'Clip {number}: mancano riferimenti o primo frame.'
                elif clip.get('join') == 'continuous' and not deferred and (
                    index == 0 or not first or first != scene_clips[index - 1].get('last_frame_asset_id')
                ):
                    problem = (
                        f'Clip {number}: un raccordo continuo richiede una clip precedente.'
                        if index == 0 else
                        f'Clip {number - 1} → {number}: assegna lo stesso asset verificato '
                        'come ultimo frame della prima clip e primo frame della seconda.'
                    )
                else:
                    continue
                return json.dumps({'error': problem, 'submitted': False}, ensure_ascii=False)
            segments = list(scene_clips)
            if segments:
                # The first clip has no incoming transition.
                segments[0] = dict(segments[0])
                segments[0].pop('join', None)
            payload = {'project_id':project_id,'request_id':request_id,'original_instruction':original_instruction,
                       'resolution':resolution,'aspect_ratio':aspect_ratio,'scene':True,
                       'total_duration':total_duration,'segments':segments}
        else:
            frame_asset_ids = frame_asset_ids or []
            segment_instructions = segment_instructions or []
            for number, instruction in enumerate(segment_instructions, 1):
                if _INTERNAL_ASSET_REFERENCE.search(instruction):
                    return json.dumps({
                        'code': 'VIDEO_PROMPT_INTERNAL_REFERENCE',
                        'error': f'Clip {number}: il prompt contiene un identificativo interno. Usa nel testo il ruolo delle immagini e passa gli ID nei campi degli asset.',
                        'submitted': False,
                    }, ensure_ascii=False)
            expected = len(frame_asset_ids) - (0 if open_ending else 1)
            if (not 2<=expected<=13 or len(frame_asset_ids)>14 or len(segment_instructions)!=expected
                    or (segment_durations is not None and len(segment_durations)!=len(segment_instructions))):
                return json.dumps({'error':'Piano non valido: servono da 2 a 13 clip, una per coppia più il finale libero se richiesto.'})
            durations=segment_durations if segment_durations is not None else [None]*len(segment_instructions)
            minimum, maximum = flora_limits(video_model) if video_model in FLORA_MODELS else (2, 30) if video_model == 'wan-3.0' else (4, 30) if video_model == 'magi-2' else (4, 15) if video_model in ('seedance-2.0', 'minimax-h3-max', *FLORA_MODELS) else (3, 10)
            if any(d is not None and (type(d) is not int or not minimum <= d <= maximum) for d in durations):
                return json.dumps({'error':f'Ogni clip deve durare {minimum}–{maximum} secondi.'})
            payload={'project_id':project_id,'request_id':request_id,'original_instruction':original_instruction,
                     'frame_asset_ids':frame_asset_ids,'segments':[{'instruction':s,'duration':d, **({'video_model':video_model} if video_model in ('magi-2', 'wan-3.0', 'seedance-2.0', 'minimax-h3-max', *FLORA_MODELS) else {})}
                         for s,d in zip(segment_instructions,durations)],
                     'resolution':resolution,'aspect_ratio':aspect_ratio}
            if open_ending:
                payload['open_ending'] = True
        try:
            for clip in payload['segments']:
                resolve_resolution(clip.get('video_model') or 'omni', clip.get('render_resolution') or resolution)
        except ValueError as error:
            return json.dumps({'error':str(error), 'submitted':False}, ensure_ascii=False)
        try:
            result=call_backend_agent_endpoint('/agent/create-sequence',payload,
                user_id=user_id,project_context_token=project_context_token)
            if not result.get('jobId'):
                return json.dumps({'error':'Avvio non confermato. Non ripetere.', 'uncertain':True})
            if result.get('status')=='UNKNOWN':
                return json.dumps({'error':'Pianificazione non confermata. Verificare il piano nel progetto.',
                                   'job_id':result['jobId'],'uncertain':True})
            return json.dumps({'action':'omni_video_started','generation_type':('scene' if result.get('scene') else 'sequence'),
                'job_id':result['jobId'],'node_id':result.get('nodeId'),
                'status':result.get('status','PROCESSING'),'scene':bool(result.get('scene')),
                'resolution':result.get('resolution'),
                'message':('Scena avviata. Le clip saranno montate in un unico video.' if scene_clips is not None
                           else 'Piano sequenza avviato. Le clip saranno unite in un unico video.')},ensure_ascii=False)
        except Exception as error:
            from app.backend_errors import BackendAgentError
            if isinstance(error,BackendAgentError):return json.dumps(error.result(),ensure_ascii=False)
            return json.dumps({'error':'Esito avvio piano sequenza non confermato. Non ripetere.', 'uncertain':True})

# framebutcher: project-speech-v2

# framebutcher-audio-minimax-v1

# framebutcher-fal-h3-max-2

# framebutcher: flora-minimax-catalog-v1
