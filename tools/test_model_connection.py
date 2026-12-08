"""Opt-in neutral model probe through the PC API; no provider key arguments."""
import argparse
import json
import sys
from urllib.parse import urlparse
import httpx


def main():
    parser=argparse.ArgumentParser(description='Metadata check, or explicitly authorized neutral Test reply. Never sends a campaign/profile/audio.')
    parser.add_argument('--url',default='http://127.0.0.1:3002')
    parser.add_argument('--connection',required=True,help='Saved connection UUID; find it using GET /api/model-connections.')
    parser.add_argument('--model',help='Exact provider model ID. Required for Test reply.')
    parser.add_argument('--allow-billable',action='store_true',help='Authorize one small neutral generation request; may incur API charges.')
    parser.add_argument('--language',choices=('en','pt-BR'),default='pt-BR')
    args=parser.parse_args();url=urlparse(args.url)
    if url.scheme!='http' or url.hostname not in {'localhost','127.0.0.1','::1'} or url.username or url.password or url.path or url.query or url.fragment:parser.error('Use the PC loopback HTTP origin only.')
    if args.allow_billable and not args.model:parser.error('--allow-billable requires --model.')
    try:
        with httpx.Client(timeout=200,trust_env=False,follow_redirects=False) as client:
            connections=client.get(args.url+'/api/model-connections');connections.raise_for_status()
            row=next((c for c in connections.json()['connections'] if c['id']==args.connection),None)
            if row is None:parser.error('Saved connection not found.')
            body={'expected_version':row['version'],**({'model':args.model} if args.model else {})}
            action='test-reply' if args.allow_billable else 'check'
            if args.allow_billable:body.update(allow_billable=True,language=args.language)
            result=client.post(args.url+'/api/model-connections/'+row['id']+'/'+action,json=body);result.raise_for_status();value=result.json()
            print(json.dumps(value,ensure_ascii=False,indent=2));return 0 if value['state']=='ready' else 1
    except (httpx.HTTPError,ValueError,KeyError):
        print('PC model check failed. Verify the app address, connection and API status; provider secrets are not printed.',file=sys.stderr);return 1


if __name__=='__main__':raise SystemExit(main())
