"""Narrow exact-span claims. Never consult a roster or infer a true identity."""
import re

SELF=re.compile(r"(?<!\w)(?:my name is|call me|you can call me|meu nome [ée]|(?:eu )?me chamo|chamo-me|(?:voc[êe] )?pode me chamar de)\s+",re.I)
THIRD=re.compile(r"(?<!\w)(?:this is|his name is|her name is|(?:este|esta|esse|essa) [ée]|(?:o nome (?:dele|dela) [ée])|(?:ele|ela) se chama)\s+",re.I)
NEGATIVE_PREFIX=re.compile(r"(?:\bnot|\bn[ãa]o|\bif|\bse|\bsays?|\bsaid|\bdisse|\bescrev\w*|\basks?|\basked|\bpergunt\w*)\s*[,::]?\s*(?:that|que)?\s*$",re.I)
NAME=re.compile(r"[\wÀ-ÖØ-öø-ÿ][\wÀ-ÖØ-öø-ÿ'’\-]*(?:\s+[\wÀ-ÖØ-öø-ÿ][\wÀ-ÖØ-öø-ÿ'’\-]*){0,7}",re.UNICODE)
STOP=re.compile(r"\s+(?:and|but|because|so|for now|from now on|e|mas|porque|pois|para|por enquanto|a partir de agora|estou|sou|i am|i'm)\b",re.I)
INVALID={'a','an','um','uma','wizard','mago','warrior','guerreiro','fighter','cleric','clérigo','not','não','nao','unknown','desconhecido'}
REPORT_OR_NEGATION=re.compile(r"\b(?:if|se|pretend|finja|imagine|imagin[ea]|never|nunca|don['’]t|do not|not|n[ãa]o|said|says?|told|asked|disse|diz|pergunt\w*|they call|friends call|enemies call)\b",re.I)


def extract_introductions(text):
    result=[]
    for pattern,subject in ((SELF,'self'),(THIRD,'other')):
        for match in pattern.finditer(text):
            prefix=text[:match.start()]
            # Quoted/reported/hypothetical/negated introductions are reviewable,
            # never silently committed as the current speaker's name.
            clause=re.split(r'[.!?;\n]',prefix)[-1]
            single_open=len(re.findall(r"(?<!\w)['‘](?=\w|$)",prefix));single_close=len(re.findall(r"(?<=\w)['’](?!\w)",prefix))
            quoted=prefix.count('"')%2 or prefix.count('“')>prefix.count('”') or single_open>single_close or bool(NEGATIVE_PREFIX.search(prefix)) or bool(REPORT_OR_NEGATION.search(clause))
            start=match.end()
            while start<len(text) and text[start] in ' "“\'‘':start+=1
            name=NAME.match(text,start)
            if not name:continue
            value=name.group();stop=STOP.search(value)
            if stop:value=value[:stop.start()]
            value=value.strip().rstrip("'’");end=start+len(value)
            if not value or len(value)>120:continue
            words=value.split();explicit=match.group().casefold()
            valid=not quoted and all(not any(ch.isdigit() or ch=='_' for ch in w) for w in words) and words[0].casefold() not in INVALID
            # A lower-case trailing phrase can look like a multiword name.
            # Abstain rather than silently learn prose as somebody's surname.
            if len(words)>1 and any(w.casefold() not in {'da','de','do','dos','das','of','the','van','von'} and not w[0].isupper() for w in words):valid=False
            # Unpunctuated trailing prose and sentence fragments need review.
            following=text[end:].lstrip()
            if len(words)>5 or following and following[0] not in '.,!?;:"”\'’' and not STOP.match(text[end:]):valid=False
            if subject=='self' and re.search(r'\b(?:my character|meu personagem|minha personagem)\b',prefix,re.I):valid=False
            result.append({'subject':subject,'name':value,'start':start,'end':end,'statement_start':match.start(),'statement_end':end,'quote':text[match.start():end],
                           'basis':'preferred_alias' if 'call' in explicit or 'chamar' in explicit else 'self_introduction' if subject=='self' else 'third_party_introduction',
                           'confidence':'direct' if valid else 'review','reason':'Exact first-person/targeted name claim.' if valid else 'Quoted, ambiguous or incomplete evidence requires GM review.'})
    return sorted(result,key=lambda r:r['start'])
