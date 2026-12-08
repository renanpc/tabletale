"""Local voice choices; shared by the app and standalone speech worker."""
VOICES={
    'pt-BR': [('pm_santa','Santa','Masculine'),('pm_alex','Alex','Masculine'),('pf_dora','Dora','Feminine')],
    'en': [('am_michael','Michael','Masculine'),('am_adam','Adam','Masculine'),('af_heart','Heart','Feminine')],
}

def speech_engine(settings,language):
    return settings.get('engine') or (settings.get('portuguese_engine','chatterbox') if language=='pt-BR' else 'chatterbox')

def builtin_voice(settings,language):
    choices=VOICES.get(language)
    if not choices:raise ValueError('Unsupported campaign language.')
    voice=settings.get('builtin_voice') or (settings.get('portuguese_voice','pm_santa') if language=='pt-BR' else 'am_michael')
    if voice not in {v[0] for group in VOICES.values() for v in group}:raise ValueError('Choose a supported local voice.')
    if language=='pt-BR' and not settings.get('builtin_voice') and voice not in {v[0] for v in choices}:raise ValueError('Choose a supported Brazilian Portuguese voice.')
    if voice not in {v[0] for v in choices}:
        # A campaign language change maps a built-in voice to the same named
        # slot in the other language. The UI displays this effective selection.
        slot=next((i for group in VOICES.values() for i,v in enumerate(group) if v[0]==voice),0)
        voice=choices[slot][0]
    return voice
