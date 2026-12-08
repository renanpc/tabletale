import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {InputCorrectionEditor} from './components/InputCorrectionEditor';
import type {Turn} from './conversations';

const turn={id:'turn',character_id:'npc',user_text:'My name is Alarik.',attempt:1,attribution_version:1} as Turn;
beforeEach(()=>{sessionStorage.clear();});afterEach(()=>{cleanup();vi.unstubAllGlobals();});

it('preserves one pending correction command after a lost acknowledgement',async()=>{
 const bodies:Record<string,unknown>[]=[],applied=vi.fn();
 vi.stubGlobal('fetch',vi.fn(async(_path:string,options:RequestInit)=>{bodies.push(JSON.parse(options.body as string));if(bodies.length===1)throw new Error('Acknowledgement lost');return {ok:true,json:async()=>({turn:{...turn,attribution_version:2}})};}));
 const props={turn,manual:null,activationId:'a',clientId:'client',onBeforeApply:vi.fn(),onApplied:applied,onCancel:vi.fn()};
 const view=render(<InputCorrectionEditor {...props}/>);
 fireEvent.change(screen.getByLabelText('Corrected accepted transcript'),{target:{value:'My name is Alaric.'}});fireEvent.change(screen.getByLabelText('Correction reason'),{target:{value:'Spelling correction'}});fireEvent.click(screen.getByLabelText(/I confirm the correction/));fireEvent.click(screen.getByRole('button',{name:'Apply input correction'}));
 await screen.findByText(/Acknowledgement lost/);expect(sessionStorage.getItem('rpg:input-correction:turn')).toBeTruthy();
 view.unmount();render(<InputCorrectionEditor {...props} turn={{...turn,attribution_version:2}}/>);
 fireEvent.click(screen.getByRole('button',{name:'Retry unconfirmed correction'}));await screen.findByRole('button',{name:'Apply input correction'});
 expect(bodies[1]).toEqual(bodies[0]);expect(applied).toHaveBeenCalledOnce();expect(sessionStorage.getItem('rpg:input-correction:turn')).toBeNull();
});
