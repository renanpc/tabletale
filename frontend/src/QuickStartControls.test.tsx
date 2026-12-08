import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,beforeEach,it,expect,vi} from 'vitest';
import {QuickStartControls} from './components/QuickStartControls';
import {capturedChoice,readRecognitionModes} from './quickStart';
import type {CampaignPlayers} from './campaignPlayers';
const players={context_id:'context',players:[{id:'one',name:'Alex',casting_id:'cast',casting_version:1,role:'player_character',voice_saved:false,archived:false}]} as CampaignPlayers;
beforeEach(()=>localStorage.clear());afterEach(cleanup);
function show(choice='auto',paused=true){const onChoice=vi.fn(),onModes=vi.fn();render(<QuickStartControls players={players} choice={choice} paused={paused} disabled={false} starting={false} modes={{single:true,multiple:true}} feedback={<p>Automatic feedback</p>} onToggle={vi.fn()} onChoice={onChoice} onModes={onModes}/>);return {onChoice,onModes};}
it('offers campaign player and GM shortcuts without requiring enrollment',()=>{
 const {onChoice}=show();fireEvent.click(screen.getByRole('button',{name:'Talk as Alex'}));expect(onChoice).toHaveBeenLastCalledWith('one');fireEvent.click(screen.getByRole('button',{name:'Talk as GM'}));expect(onChoice).toHaveBeenLastCalledWith('gm');
});
it('highlights a direct speaker and can return to automatic mode',()=>{
 const {onChoice}=show('one',false);expect(screen.getByText('Speaking as Alex')).toBeTruthy();expect(screen.getByRole('button',{name:'Talk as Alex'}).getAttribute('aria-pressed')).toBe('true');expect(screen.getByText('Recognition skipped')).toBeTruthy();fireEvent.click(screen.getByRole('button',{name:'Use automatic'}));expect(onChoice).toHaveBeenCalledWith('auto');
});
it('controls single and multiple recognition independently and locks changes while talking',()=>{
 const {onModes}=show();fireEvent.click(screen.getByRole('checkbox',{name:'Single speaker'}));expect(onModes).toHaveBeenLastCalledWith({single:false,multiple:true});cleanup();show('auto',false);expect((screen.getByRole('checkbox',{name:'Multiple speakers'}) as HTMLInputElement).disabled).toBe(true);
});
it('reads preferences per campaign and freezes the direct choice separately',()=>{
 localStorage.setItem('rpg:recognition-modes:campaign',JSON.stringify({single:false,multiple:true}));expect(readRecognitionModes('campaign')).toEqual({single:false,multiple:true});expect(readRecognitionModes('other')).toEqual({single:true,multiple:true});
 const modes={single:true,multiple:false},snapshot=capturedChoice('auto',players,modes);modes.single=false;expect(snapshot.recognition_modes?.single).toBe(true);
 expect(capturedChoice('one',players,modes)).toEqual({manual_speaker:{table_session_id:'context',casting_id:'cast',expected_casting_version:1,role:'player_character'}});expect(capturedChoice('gm',players,modes)).toEqual({manual_role:'gm_narration'});
});
