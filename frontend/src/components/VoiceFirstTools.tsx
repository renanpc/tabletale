import {useEffect,useId,useRef,type ReactNode} from 'react';
import {createPortal} from 'react-dom';

/** Keep durable review editors mounted while their optional dialog is closed. */
export function ToolSlot({simple,target,children}:{simple:boolean;target:HTMLElement|null;children:ReactNode}){
 return simple?(target?createPortal(children,target):null):children;
}
export function VoiceDialog({open,title,onClose,children}:{open:boolean;title:string;onClose:()=>void;children:ReactNode}){
 const dialog=useRef<HTMLDialogElement>(null),titleId=useId();
 useEffect(()=>{const node=dialog.current;if(!node)return;if(open&&!node.open){if(node.showModal)node.showModal();else node.setAttribute('open','');}else if(!open&&node.open){if(node.close)node.close();else node.removeAttribute('open');}},[open]);
 return <dialog ref={dialog} className="voice-dialog" aria-labelledby={titleId} onCancel={e=>{e.preventDefault();onClose();}}><header><h2 id={titleId}>{title}</h2><button aria-label={`Close ${title.toLowerCase()}`} onClick={onClose}>Close</button></header>{children}</dialog>;
}
