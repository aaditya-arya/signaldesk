"""Per-workspace process locks released by the OS after a crash."""
import os
from contextlib import contextmanager

@contextmanager
def exclusive(path):
    path.parent.mkdir(parents=True,exist_ok=True)
    handle=path.open('a+b');handle.write(b'0');handle.flush();handle.seek(0)
    try:
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError:
        handle.close();raise RuntimeError('Another SignalDesk process owns '+path.name)
    try:yield
    finally:handle.close()
