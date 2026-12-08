"""A streaming sentence is heard only after every one of its pieces was heard."""
import json

def stream_groups(chunks):
    groups={}
    for row in chunks:
        envelope=json.loads(row['envelope_json'])
        if envelope.get('stream_segment_id'):
            groups.setdefault(envelope['stream_segment_id'],[]).append((envelope,bool(row['playback_complete'])))
    return groups

def group_complete(pieces,require_played=True):
    indexes=[p.get('stream_piece') for p,_ in pieces]
    return bool(pieces) and indexes==list(range(len(pieces))) and all(p.get('stream_final') is False for p,_ in pieces[:-1]) and pieces[-1][0].get('stream_final') is True and (not require_played or all(played for _,played in pieces))

def streams_complete(chunks,require_played=True):
    return all(group_complete(pieces,require_played) for pieces in stream_groups(chunks).values())

def heard_text(chunks):
    groups=stream_groups(chunks);result=[]
    for row in chunks:
        envelope=json.loads(row['envelope_json']);segment=envelope.get('stream_segment_id')
        if segment:
            if envelope.get('stream_final') and group_complete(groups[segment]):result.append(envelope['text'])
        elif row['playback_complete']:result.append(envelope['text'])
    return ''.join(result)
