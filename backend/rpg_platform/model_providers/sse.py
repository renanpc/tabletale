"""Bound SSE records even when the transport splits UTF-8 or line endings."""
async def sse_events(response,limit=1048576):
    pending=bytearray();parts=[];size=0;event=None
    async for chunk in response.aiter_bytes():
        split=chunk.split(b'\n')
        for index,part in enumerate(split):
            if len(pending)+len(part)>limit:raise ValueError('SSE line limit')
            pending.extend(part)
            if index==len(split)-1:continue
            size+=len(pending)+1
            line=pending.decode('utf-8').rstrip('\r');pending.clear()
            if size>limit:raise ValueError('SSE event limit')
            if not line:
                if parts:yield event,'\n'.join(parts)
                parts=[];event=None;size=0
            elif line.startswith('data:'):parts.append(line[5:].removeprefix(' '))
            elif line.startswith('event:'):event=line[6:].strip()
    # Legacy local streams may omit their last separator. Cloud protocols
    # additionally require their semantic terminal event, never EOF alone.
    if pending:
        line=pending.decode('utf-8').rstrip('\r')
        if line.startswith('data:'):parts.append(line[5:].removeprefix(' '))
    if parts:yield event,'\n'.join(parts)


async def sse_data(response):
    async for _,data in sse_events(response):yield data
