# framebutcher: seedance-2.0-v1
"""Native output sizes for FrameButcher's video providers."""

NATIVE_RESOLUTIONS = {
    'minimax-h3-max-turbo-flora': ('480p', '768p', '1080p'),
    'minimax-h3-max': ('480p', '768p', '1080p'),
    'seedance-2.0': ('480p', '720p', '1080p', '4k'),
    'omni': ('360p', '720p', '1080p', '4k'),
    'wan-3.0': ('480p', '720p', '1080p'),
    'minimax-h3': ('768p', '2k'),
    'minimax-h3-lite': ('480p', '768p'),
    'minimax-h3-highspeed': ('768p',),
    'magi-2': ('1080p',),
}
HEIGHT = {'360p': 360, '480p': 480, '720p': 720, '768p': 768,
          '1080p': 1080, '2k': 1440, '4k': 2160}


from app.flora_catalog import MODELS as FLORA_MODELS, options as flora_options
FLORA_NATIVE = {key: tuple(value.lower() for value in flora_options(key,'resolution')) for key in FLORA_MODELS}
NATIVE_RESOLUTIONS.update(FLORA_NATIVE)


def resolve_resolution(model, requested=None, project_resolution='1080p'):
    if model in FLORA_NATIVE and str(requested).lower() == '720p' and '768p' in FLORA_NATIVE[model]:
        return '768p'
    if model in FLORA_NATIVE and not FLORA_NATIVE[model]:
        if (requested or 'auto').lower() != 'auto':
            raise ValueError(f'{model}: FLORA decide la risoluzione. Seleziona auto.')
        return (project_resolution or '1080p').lower()
    supported = NATIVE_RESOLUTIONS.get(model)
    if not supported:
        raise ValueError(f'Modello video sconosciuto: {model}.')
    requested = (requested or 'auto').strip().lower()
    if requested == 'auto':
        height = HEIGHT.get((project_resolution or '').lower(), 1080)
        return min(supported, key=lambda value: (abs(HEIGHT[value] - height), HEIGHT[value]))
    if requested in supported:
        return requested
    if requested == '720p' and model.startswith('minimax-') and '768p' in supported:
        return '768p'
    raise ValueError(f'{model} supporta {", ".join(supported)}. Risoluzione richiesta: {requested}.')

# framebutcher-fal-h3-max-2

# framebutcher: flora-minimax-catalog-v1
