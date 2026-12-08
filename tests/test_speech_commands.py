import concurrent.futures,json,os,subprocess,sys
from uuid import uuid4

def test_worker_can_import_scipy_with_open_input_and_receive_cancellation():
    code="""import sys
from rpg_platform.speech_commands import SpeechCommands
commands=iter(SpeechCommands(sys.stdin))
command,cancel=next(commands)
import scipy.linalg
print('imported',flush=True)
print('cancelled' if cancel.wait(10) else 'not cancelled',flush=True)
commands.close()
"""
    process=subprocess.Popen([sys.executable,'-u','-c',code],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,creationflags=0x08000000 if os.name=='nt' else 0)
    pool=concurrent.futures.ThreadPoolExecutor(max_workers=1);job=str(uuid4())
    try:
        process.stdin.write((json.dumps({'op':'prepare','snapshot':{'job_id':job}})+'\n').encode());process.stdin.flush()
        assert pool.submit(process.stdout.readline).result(timeout=15).strip()==b'imported'
        process.stdin.write((json.dumps({'op':'cancel','job_id':job})+'\n').encode());process.stdin.flush()
        assert pool.submit(process.stdout.readline).result(timeout=15).strip()==b'cancelled'
        process.stdin.close();process.wait(timeout=10);assert process.returncode==0
    finally:
        if process.poll() is None:
            if os.name=='nt':subprocess.run(['taskkill.exe','/PID',str(process.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=0x08000000)
            else:process.kill()
        process.wait(timeout=10);pool.shutdown(wait=True)
