"""Bounded voice directions; model-written instructions are never executed."""
POLICY='npc-expression-v1'
TEMPLATE='npc-expression-clear-v2'
TONES=('neutral','warm','curious','impatient','worried','whispered')
DIRECTIONS={
 'warm':'Speak with gentle warmth and friendliness, without exaggerated cheerfulness.',
 'curious':'Speak with natural curiosity and interest, without sounding surprised or theatrical.',
 'impatient':'Sound clearly impatient and annoyed, as if you have already waited too long. Use a firm, clipped delivery, brisk rhythm and pointed emphasis. Do not sound cheerful or reassuring. Do not shout or change the words.',
 'worried':'Speak with subtle concern and uncertainty. Do not cry or exaggerate.',
 'whispered':'Speak in a quiet, natural whisper while keeping the words clear.',
}
def supported(settings,voice):
 return bool(voice and voice.get('settings',{}).get('engine')=='qwen3' and settings.qwen_backend=='fast' and settings.speech_device=='cuda')
def automatic(config):return config.get('voice_expression',{}).get('enabled') is True
def instruction(expression,language,device):
 if not expression or device!='cuda' or expression.get('policy')!=POLICY:return None
 direction=DIRECTIONS.get(expression.get('tone'))
 if not direction:return None
 return ('Speak in natural Brazilian Portuguese. ' if language=='pt-BR' else 'Speak in English. ')+direction+' Keep the same speaker identity, accent and vocal character. Read only the supplied dialogue.'
def prompt():
 return ('\nVOICE DELIVERY OUTPUT: Return exactly one JSON object with delivery first and text second: '
         '{"delivery":{"tone":"neutral"},"text":"Your complete spoken reply."}. '
         'Choose one tone from neutral, warm, curious, impatient, worried, whispered, matching your personality and the current exchange. '
         'Use subtle expression and neutral when uncertain. The text must contain your complete natural reply in the campaign language, '
         'with final punctuation. Do not include emotion labels, stage directions or JSON inside text. '
         'Use valid JSON escaping. No markdown fences or additional commentary. This envelope is an output format, not something to say aloud.')
