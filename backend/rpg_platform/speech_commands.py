"""Bounded worker input queue with job-scoped cooperative cancellation."""
import json
import os
from queue import Queue
from threading import Event,Lock,Thread
from uuid import UUID

class SpeechCancelled(Exception):pass

class SpeechCommands:
    def __init__(self,stream):
        self.queue=Queue(maxsize=8);self.events={};self.lock=Lock()
        Thread(target=self._read,args=(stream,),daemon=True).start()

    def _read(self,stream):
        # A blocking TextIOWrapper.readline holds its buffered-reader lock.
        # ML imports may call stdin.isatty(), so use the file descriptor directly.
        def lines():
            try:descriptor=stream.fileno()
            except (AttributeError,OSError):
                yield from stream
                return
            if os.name=='nt':
                # Polling avoids Windows stdin-read/DLL initialization locks;
                # even a blocking native read can hang SciPy's BLAS import.
                import ctypes,msvcrt
                from ctypes import wintypes
                read=ctypes.WinDLL('kernel32',use_last_error=True).ReadFile
                read.argtypes=[wintypes.HANDLE,wintypes.LPVOID,wintypes.DWORD,ctypes.POINTER(wintypes.DWORD),wintypes.LPVOID]
                read.restype=wintypes.BOOL
                peek=ctypes.WinDLL('kernel32',use_last_error=True).PeekNamedPipe
                peek.argtypes=[wintypes.HANDLE,wintypes.LPVOID,wintypes.DWORD,wintypes.LPVOID,ctypes.POINTER(wintypes.DWORD),wintypes.LPVOID]
                peek.restype=wintypes.BOOL
                handle=msvcrt.get_osfhandle(descriptor);buffer=ctypes.create_string_buffer(65536)
                def read_block():
                    available=wintypes.DWORD()
                    while True:
                        if not peek(handle,None,0,None,ctypes.byref(available),None):
                            if ctypes.get_last_error() in {109,232}:return b''
                            raise ctypes.WinError(ctypes.get_last_error())
                        if available.value:break
                        Event().wait(.02)
                    count=wintypes.DWORD()
                    if not read(handle,buffer,min(len(buffer),available.value),ctypes.byref(count),None):
                        if ctypes.get_last_error() in {109,232}:return b''
                        raise ctypes.WinError(ctypes.get_last_error())
                    return buffer.raw[:count.value]
            else:
                def read_block():return os.read(descriptor,65536)
            pending=b''
            while True:
                block=read_block()
                if not block:break
                pending+=block
                while b'\n' in pending:
                    line,pending=pending.split(b'\n',1)
                    yield line.decode('utf-8')
        for line in lines():
            try:
                command=json.loads(line)
                if command.get('op')=='cancel':
                    key=str(UUID(command['job_id']))
                    with self.lock:
                        if key in self.events:self.events[key].set()
                    continue
                key=str(UUID(command['snapshot']['job_id']));event=Event()
                with self.lock:self.events[key]=event
                self.queue.put((command,event,key))
            except (ValueError,TypeError,KeyError):self.queue.put(({'op':'invalid'},Event(),None))
        with self.lock:
            for event in self.events.values():event.set()
        self.queue.put(None)

    def __iter__(self):
        while True:
            item=self.queue.get()
            if item is None:return
            command,event,key=item
            try:yield command,event
            finally:
                with self.lock:
                    if self.events.get(key) is event:self.events.pop(key,None)

def checkpoint(event):
    if event.is_set():raise SpeechCancelled()
