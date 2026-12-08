"""Bounded UTF-8 NDJSON framing, independent of transport chunk boundaries."""
import json

async def ndjson_objects(response,limit=1048576):
    pending=bytearray()
    async for chunk in response.aiter_bytes():
        parts=chunk.split(b'\n')
        for index,part in enumerate(parts):
            if len(pending)+len(part)>limit:raise ValueError('NDJSON record exceeds the frame limit')
            pending.extend(part)
            if index<len(parts)-1:
                if pending.strip():yield json.loads(pending.decode('utf-8'))
                pending.clear()
    if pending.strip():yield json.loads(pending.decode('utf-8'))
