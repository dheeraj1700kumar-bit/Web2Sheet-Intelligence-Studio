"""Cross-process mutual exclusion for the laptop's one local model."""
import contextlib,os,tempfile,time
from pathlib import Path
@contextlib.contextmanager
def model_gate(timeout=1500):
    path=Path(tempfile.gettempdir())/'web2sheet-local-ollama.lock'
    with path.open('a+b') as f:
        f.seek(0,2)
        if f.tell()==0:f.write(b'0');f.flush()
        acquired=False;end=time.monotonic()+timeout
        try:
            while not acquired:
                f.seek(0)
                try:
                    if os.name=='nt':
                        import msvcrt;msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
                    else:
                        import fcntl;fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
                    acquired=True
                except OSError:
                    if time.monotonic()>=end:raise TimeoutError('Another model task is still running. Retry later.')
                    time.sleep(.5)
            yield
        finally:
            if acquired:
                f.seek(0)
                if os.name=='nt':
                    import msvcrt;msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
                else:
                    import fcntl;fcntl.flock(f.fileno(),fcntl.LOCK_UN)
