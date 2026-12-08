"""OS-backed credentials. Values never enter ordinary settings or SQLite."""
import ctypes
from ctypes import wintypes
import hashlib
import os
from pathlib import Path
from ..library import LibraryError


class CredentialUnavailable(RuntimeError):pass


class WindowsCredentialStore:
    def __init__(self):
        self.api=None
        if os.name!='nt':return
        class Credential(ctypes.Structure):
            _fields_=[('Flags',wintypes.DWORD),('Type',wintypes.DWORD),('TargetName',wintypes.LPWSTR),('Comment',wintypes.LPWSTR),
                      ('LastWritten',wintypes.FILETIME),('CredentialBlobSize',wintypes.DWORD),('CredentialBlob',ctypes.POINTER(ctypes.c_ubyte)),
                      ('Persist',wintypes.DWORD),('AttributeCount',wintypes.DWORD),('Attributes',ctypes.c_void_p),('TargetAlias',wintypes.LPWSTR),('UserName',wintypes.LPWSTR)]
        try:
            self.Credential=Credential;self.api=ctypes.WinDLL('Advapi32.dll',use_last_error=True)
            self.api.CredWriteW.argtypes=[ctypes.POINTER(Credential),wintypes.DWORD];self.api.CredWriteW.restype=wintypes.BOOL
            self.api.CredReadW.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,ctypes.POINTER(ctypes.POINTER(Credential))];self.api.CredReadW.restype=wintypes.BOOL
            self.api.CredDeleteW.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD];self.api.CredDeleteW.restype=wintypes.BOOL
            self.api.CredFree.argtypes=[ctypes.c_void_p];self.api.CredFree.restype=None
        except (OSError,AttributeError):self.api=None

    def require(self):
        if self.api is None:raise CredentialUnavailable('Secure Windows credential storage is unavailable. Use a server environment credential.')

    def get(self,target):
        self.require();pointer=ctypes.POINTER(self.Credential)()
        if not self.api.CredReadW(target,1,0,ctypes.byref(pointer)):
            if ctypes.get_last_error()==1168:return None
            raise CredentialUnavailable('Windows credential storage could not be read.')
        try:return ctypes.string_at(pointer.contents.CredentialBlob,pointer.contents.CredentialBlobSize).decode('utf-8')
        finally:self.api.CredFree(pointer)

    def set(self,target,value):
        self.require();raw=value.encode('utf-8');blob=(ctypes.c_ubyte*len(raw)).from_buffer_copy(raw)
        credential=self.Credential();credential.Type=1;credential.TargetName=target;credential.UserName='TableTale';credential.CredentialBlobSize=len(raw);credential.CredentialBlob=blob;credential.Persist=2
        if not self.api.CredWriteW(ctypes.byref(credential),0):raise CredentialUnavailable('Windows refused to save the credential. No plaintext fallback was used.')

    def delete(self,target):
        self.require()
        if not self.api.CredDeleteW(target,1,0) and ctypes.get_last_error()!=1168:raise CredentialUnavailable('Windows refused to remove the credential.')


class Credentials:
    ENV={'openai':'RPG_OPENAI_API_KEY','anthropic':'RPG_ANTHROPIC_API_KEY','ollama':'RPG_OLLAMA_API_KEY'}
    def __init__(self,root,backend=None,environ=None):
        namespace=hashlib.sha256(str(Path(root).resolve()).casefold().encode()).hexdigest()[:32]
        self.prefix='RPGPlatform/Models/'+namespace+'/'
        self.backend=backend if backend is not None else WindowsCredentialStore();self.environ=os.environ if environ is None else environ

    def target(self,connection):return self.prefix+connection['id']

    def get(self,connection):
        if connection['mode']=='local':return None
        variable=self.ENV[connection['provider']]
        value=self.environ.get(variable)
        value=value if value else self.backend.get(self.target(connection))
        if value and (len(value.encode('utf-8'))>2400 or any(ord(c)<33 or ord(c)>126 for c in value)):raise CredentialUnavailable('The configured provider credential is invalid. Replace it on the PC or fix its server environment variable.')
        return value

    def status(self,connection):
        if connection['mode']=='local':return {'required':False,'present':False,'source':None,'storage_available':True}
        variable=self.ENV[connection['provider']]
        if self.environ.get(variable):return {'required':True,'present':True,'source':'environment','storage_available':True}
        try:present=bool(self.backend.get(self.target(connection)));available=True
        except CredentialUnavailable:present=False;available=False
        return {'required':True,'present':present,'source':'windows' if present else None,'storage_available':available}

    def change(self,connection,value=None):
        if connection['mode']!='cloud':raise LibraryError(422,'Local connections do not use a provider API key.')
        try:
            if value is None:self.backend.delete(self.target(connection))
            else:
                value=value.strip()
                if not value or len(value)>2400 or any(ord(c)<33 or ord(c)>126 for c in value):raise LibraryError(422,'Enter a nonempty printable API key of at most 2400 bytes, without internal spaces or control characters.')
                self.backend.set(self.target(connection),value)
        except CredentialUnavailable as exc:raise LibraryError(503,str(exc)) from None
