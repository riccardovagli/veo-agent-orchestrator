"""FLORA model contracts, exported by the workspace owner from GET /api/v1/models."""
import json
import math
from pathlib import Path

TURBO = 'minimax-h3-max-turbo-flora'
ENTRIES = {row['model_id']: row for row in json.loads(
    Path(__file__).with_name('flora_minimax.json').read_text(encoding='utf-8')
)['models']}
MODELS = (*ENTRIES, TURBO)
MEDIA = {'image_url', 'image_urls', 'audio_url', 'audio_urls', 'video_url', 'video_urls'}


def specs(model):
    return {p['name']: p for p in ENTRIES[model]['params']}


def turbo_route(first, last):
    return ('f2v' if last else 'i2v' if first else 't2v') + '-minimax-h3-max-turbo-gateway'


def options(model, field):
    model = turbo_route(False, False) if model == TURBO else model
    return [v['value'] for v in specs(model).get(field, {}).get('options', [])]


def duration_limits(model):
    values = [int(x) for x in options(model, 'duration')]
    # When FLORA controls the length, this is a timeline estimate only.
    return (min(values), max(values)) if values else (1, 30)


def catalog_profile(model):
    real = turbo_route(False, False) if model == TURBO else model
    fields = specs(real)
    low, high = duration_limits(model)
    return dict(model=model, min_clip_seconds=low, max_first_frame_seconds=high,
                max_first_last_seconds=high, supports_last_only=False,
                reference_audio=bool({'audio_url','audio_urls'} & fields.keys()),
                supports_mixed_frames_and_references=False,
                native_resolutions=[r.lower() for r in options(model,'resolution')],
                routes=[key for key, row in ENTRIES.items() if row['name']=='MiniMax H3 Max Turbo']
                       if model == TURBO else [model],
                supports_first_frame=model == TURBO or real.startswith(('f2v-', 'i2v-')),
                supports_last_frame=model == TURBO or real.startswith('f2v-'),
                max_image_references=10 if 'image_urls' in fields and not real.startswith('f2v-') else 0,
                reference_video=bool({'video_url', 'video_urls'} & fields.keys()),
                supports_middle_frame='middle_frame_position' in fields,
                fields=list(fields), duration_selectable='duration' in fields,
                resolution_selectable='resolution' in fields)


def scalar(spec, value):
    values = [o['value'] for o in spec.get('options', [])]
    if values:
        for option in values:
            if str(option).casefold() == str(value).casefold():
                return option
        raise ValueError(f"{spec['name']}: scegli tra {', '.join(map(str, values))}.")
    kind = spec['type']
    if kind == 'bool' and type(value) is bool:
        return value
    if kind in {'int', 'seed', 'float'} and type(value) in (
            (int, float) if kind == 'float' else (int,)):
        if math.isfinite(value) and spec.get('min', value) <= value <= spec.get('max', value):
            return value
    raise ValueError(f"Valore non valido per {spec['name']}.")


def build(model, prompt, duration, resolution, ratio, *, first=None, last=None,
          middle=None, images=(), videos=(), audio=(), controls=None):
    if model == TURBO:
        model = turbo_route(first, last)
    if model not in ENTRIES:
        raise ValueError('Modello MiniMax FLORA sconosciuto.')
    mode = model.split('-', 1)[0]
    fields = specs(model)
    params = {}
    if mode == 'i2v':
        if not first or last or middle or images:
            raise ValueError('Image-to-video richiede un primo frame.')
        params['image_url'] = first
    elif mode == 'f2v':
        if not first or not last or images:
            raise ValueError('First/last richiede primo e ultimo frame. Le schede personaggio sono riferimenti distinti.')
        if middle and 'middle_frame_position' not in fields:
            raise ValueError('Questa variante non espone un frame intermedio.')
        params['image_urls'] = [first, *([middle] if middle else []), last]
    elif first or middle or last:
        raise ValueError('Questa variante riceve riferimenti, senza vincolo di fotogramma.')
    elif images:
        params['image_urls'] = list(images)
    for urls, singular, plural in [(videos, 'video_url', 'video_urls'), (audio, 'audio_url', 'audio_urls')]:
        if urls:
            if singular in fields:
                if len(urls) != 1:
                    raise ValueError(f'{model} richiede un solo {singular}.')
                params[singular] = urls[0]
            else:
                params[plural] = list(urls)
    needed = {'r2v': [images], 'v2v': [videos], 'isv2v': [videos, images],
              'ai2v': [audio, images], 'av2v': [audio, videos], 'a2v': [audio]}
    if any(not items for items in needed.get(mode, [])) or (mode == 'm2v' and not (images or videos or audio)):
        raise ValueError(f'{model}: mancano gli ingressi richiesti dalla modalità {mode}.')
    unknown = params.keys() - fields.keys()
    if unknown:
        raise ValueError(f"{model} non espone {', '.join(sorted(unknown))}.")
    for key, value in [('duration', duration), ('resolution', resolution), ('aspect_ratio', (controls or {}).get('aspect_ratio', ratio))]:
        if key in fields and value is not None:
            params[key] = scalar(fields[key], value)
    for key, value in (controls or {}).items():
        if key not in fields or key in MEDIA | {'duration','resolution'}:
            raise ValueError(f'{model}: opzione {key} non disponibile.')
        if key == 'middle_frame_position' and not middle:
            raise ValueError('La posizione intermedia richiede il relativo fotogramma.')
        params[key] = scalar(fields[key], value)
    return {'model':model, 'prompt':prompt, 'params':params}


def family_plans(plan):
    """Offer one exact route per clip from the same FLORA family, preserving its media roles."""
    if not isinstance(plan.get('segments'), list):
        return
    families = {row['name'] for row in ENTRIES.values()}
    for family in sorted(families):
        candidate = []
        for index, clip in enumerate(plan['segments']):
            media = plan_media(plan, index)
            if media is None:
                return
            first, last = media['first'], media['last']
            images, audio, videos = media['images'], media['audio'], media['videos']
            if first or last:
                modes = ['f2v'] if last else ['i2v']
            elif audio and videos:
                modes = ['av2v','m2v']
            elif audio and images:
                modes = ['ai2v','m2v']
            elif videos:
                modes = ['v2v','m2v']
            elif images:
                modes = ['r2v','m2v']
            elif audio:
                modes = ['a2v','m2v']
            else:
                modes = ['t2v']
            selected = clip.get('video_model') or ''
            if isinstance(selected, str) and ENTRIES.get(selected, {}).get('name') == family:
                modes = [selected.split('-', 1)[0], *modes]
            for mode in modes:
                match = next((key for key, row in ENTRIES.items()
                              if row['name'] == family and key.startswith(mode + '-')), None)
                if match:
                    try:
                        build(match, '', clip.get('duration'), None, plan.get('aspect_ratio'),
                              first=first, last=last, middle=clip.get('middle_frame_asset_id'),
                              images=images, audio=audio, videos=videos, controls=clip.get('flora_options'))
                    except (ValueError, TypeError):
                        continue
                    candidate.append({**clip, 'video_model': match})
                    break
            else:
                break
        if len(candidate) == len(plan['segments']):
            yield family, candidate


def plan_media(plan, index):
    clip = plan['segments'][index]
    if not isinstance(clip, dict) or not isinstance(clip.get('flora_options', {}), dict):
        return None
    frames = plan.get('frame_asset_ids') or []
    if not isinstance(frames, list):
        return None
    first = clip.get('first_frame_asset_id') or clip.get('first_frame_from_previous')
    last = clip.get('last_frame_asset_id')
    if not plan.get('scene'):
        first = frames[index] if index < len(frames) else None
        last = frames[index + 1] if index + 1 < len(frames) else None
    return dict(first=first, last=last, middle=clip.get('middle_frame_asset_id'),
                images=clip.get('reference_asset_ids') or [], audio=clip.get('reference_audio_ids') or [],
                videos=clip.get('reference_video_job_ids') or [], controls=clip.get('flora_options'))


def fits_all_segments(model, plan):
    for index, clip in enumerate(plan['segments']):
        media = plan_media(plan, index)
        if media is None:
            return False
        try:
            build(model, '', clip.get('duration'), None, plan.get('aspect_ratio'), **media)
        except (TypeError, ValueError):
            return False
    return True
