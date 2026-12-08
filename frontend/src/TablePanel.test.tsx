import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {TablePanel} from './components/TablePanel';
import type {Roster} from './table';

let roster:Roster;
beforeEach(()=>{
 roster={players:[{id:'p',campaign_id:'camp',label:'Private player',archived:false,version:1}],player_characters:[{id:'pc',campaign_id:'camp',name:'Secret PC',notes:'Private stats',archived:false,version:1},{id:'other',campaign_id:'camp',name:'Other PC',notes:'',archived:false,version:1}],sessions:[{id:'session',campaign_id:'camp',title:'Table',enabled:false,version:1}],castings:[{id:'casting',session_id:'session',player_id:'p',player_character_id:'pc',portrayal_id:'portrayal',role:'player_character',version:1}]};
 vi.stubGlobal('fetch',vi.fn(async(path:string,options?:RequestInit)=>{
  const body=options?.body?JSON.parse(options.body as string):{};
  if(path.endsWith('/table-roster'))return {ok:true,json:async()=>structuredClone(roster)};
  if(path==='/api/table-sessions/session'){roster.sessions[0]={...roster.sessions[0],...body,version:2};return {ok:true,json:async()=>roster.sessions[0]};}
  if(path==='/api/table-sessions/session/castings/casting'){roster.castings[0]={...roster.castings[0],...body,version:2};return {ok:true,json:async()=>roster.castings[0]};}
  if(path==='/api/table-attribution/preview')return {ok:true,json:async()=>({public:{role:body.selection.role,familiarity:'new_unnamed',name_known_to_npc:null}})};
  throw new Error('Unexpected request '+path);
 }));
});
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
async function open(){const detail=screen.getByText('Players & characters · private GM roster').closest('details')!;detail.open=true;fireEvent(detail,new Event('toggle'));await screen.findByText('Private player',{selector:'li'});}

it('keeps the legacy flow off by default, then exposes only an unnamed NPC preview',async()=>{
 const selected=vi.fn();render(<TablePanel campaignId="camp" npcId="npc" readOnly={false} onSelection={selected}/>);
 expect(fetch).not.toHaveBeenCalled();await open();
 expect(selected).toHaveBeenLastCalledWith(null);
 fireEvent.click(screen.getByLabelText('Enable table speaker attribution'));
 await waitFor(()=>expect((screen.getByLabelText('Speak as') as HTMLSelectElement).disabled).toBe(false));
 fireEvent.change(screen.getByLabelText('Speak as'),{target:{value:'casting'}});
 await waitFor(()=>expect(selected).toHaveBeenLastCalledWith({table_session_id:'session',casting_id:'casting',expected_casting_version:1,role:'player_character'}));
 const preview=await screen.findByLabelText('NPC-visible speaker preview');expect(preview.textContent).toContain('Unnamed participant');expect(preview.textContent).not.toContain('Secret PC');
 fireEvent.change(screen.getByLabelText('This input is'),{target:{value:'out_of_character'}});
 await waitFor(()=>expect(selected.mock.calls.at(-1)?.[0].role).toBe('out_of_character'));
});

it('updates the chosen casting version after changing the current PC',async()=>{
 roster.sessions[0].enabled=true;const selected=vi.fn();render(<TablePanel campaignId="camp" npcId="npc" readOnly={false} onSelection={selected}/>);await open();
 fireEvent.change(screen.getByLabelText('Speak as'),{target:{value:'casting'}});
 fireEvent.change(screen.getByLabelText('Player to cast'),{target:{value:'p'}});
 fireEvent.change(screen.getByLabelText('Current player character'),{target:{value:'other'}});
 fireEvent.click(screen.getByRole('button',{name:'Save portrayal'}));
 await waitFor(()=>expect(selected.mock.calls.at(-1)?.[0].expected_casting_version).toBe(2));
 expect(roster.castings[0].player_character_id).toBe('other');
});
