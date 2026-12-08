"""Install only hash-pinned, allowlisted files from the official model archive."""
import argparse
import hashlib
import json
from pathlib import Path
import tarfile

from rpg_platform.config import ROOT
from rpg_platform.speaker_catalog import SEGMENTATION_ARCHIVE,SEGMENTATION_FILES


def install(archive,destination):
    raw=Path(archive).read_bytes()
    if len(raw)!=SEGMENTATION_ARCHIVE['bytes'] or hashlib.sha256(raw).hexdigest()!=SEGMENTATION_ARCHIVE['sha256']:raise ValueError('Segmentation archive hash/size mismatch; nothing was installed.')
    files={}
    with tarfile.open(archive,mode='r:bz2') as package:
        members=package.getmembers()
        if len(members)>50 or sum(m.size for m in members)>32*1024*1024 or any(m.issym() or m.islnk() for m in members):raise ValueError('Unexpected segmentation archive members.')
        for member in members:
            name=Path(member.name).name
            if not member.isfile() or name not in SEGMENTATION_FILES:continue
            if name in files:raise ValueError('Duplicate segmentation archive file.')
            data=package.extractfile(member).read()
            if hashlib.sha256(data).hexdigest()!=SEGMENTATION_FILES[name]:raise ValueError('Segmentation artifact hash mismatch; nothing was installed.')
            files[name]=data
    if set(files)!=set(SEGMENTATION_FILES):raise ValueError('Segmentation archive is incomplete.')
    destination=Path(destination).resolve();destination.mkdir(parents=True,exist_ok=True)
    for name,data in files.items():
        temporary=destination/(name+'.installing');temporary.write_bytes(data);temporary.replace(destination/name)
    return {'installed':list(files),'license':'MIT, Copyright 2022 CNRS','archive_sha256':SEGMENTATION_ARCHIVE['sha256']}


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('archive',type=Path);args=parser.parse_args()
    print(json.dumps(install(args.archive,ROOT/'models/speaker/segmentation')))
