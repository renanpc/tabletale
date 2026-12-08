"""Local-only Basalt verification; neutral generation requires --generate."""
import argparse
import asyncio
from dataclasses import asdict
import json
from pathlib import Path
import httpx
from rpg_platform.config import Settings
from rpg_platform.model_providers.basalt import BasaltAdapter
from rpg_platform.model_providers.contracts import ModelCompleted,ModelSelection,NpcRequest,TextDelta
from rpg_platform.model_providers.settings import endpoint_for


async def probe(endpoint,model,generate):
    endpoint=endpoint_for('basalt','local',endpoint)
    selection=ModelSelection('basalt',model,endpoint)
    async with httpx.AsyncClient(trust_env=False) as client:
        adapter=BasaltAdapter(Settings(),client)
        status=await adapter.check(selection)
        catalogue=await adapter.discover_models(selection)
        result={'provider':'basalt','endpoint':endpoint,'model':model,'status':status.model_dump(mode='json'),'catalogue':asdict(catalogue),'generation_requested':generate,'campaign_content_sent':False}
        if generate:
            if status.state!='ready':raise RuntimeError('Basalt is not ready; no generation attempted.')
            # /status includes the previous answer. Keep only the busy boolean.
            busy=await client.get(endpoint+'/status',timeout=5);busy.raise_for_status()
            if busy.json().get('busy'):raise RuntimeError('Basalt is occupied; no generation attempted.')
            request=NpcRequest(('Reply only with the requested short sentence.',' Do not add explanations.'),'Diga apenas: Conexão funcionando.','pt-BR',8,1,128,0)
            events=[event async for event in adapter.stream(request,selection)]
            done=events[-1];assert isinstance(done,ModelCompleted)
            text=''.join(e.text for e in events if isinstance(e,TextDelta))
            assert text.strip() and '<think>' not in text
            result.update(text=text,completion=asdict(done))
        return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--endpoint',default='http://127.0.0.1:8080');parser.add_argument('--model',required=True);parser.add_argument('--generate',action='store_true');parser.add_argument('--output',type=Path);args=parser.parse_args()
    report=asyncio.run(probe(args.endpoint,args.model,args.generate));raw=json.dumps(report,indent=2,ensure_ascii=False)
    if args.output:args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(raw,encoding='utf-8')
    print(raw)
