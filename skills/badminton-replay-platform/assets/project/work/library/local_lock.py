import os
def exclusive(f):
    if os.name=='nt':
        import msvcrt
        f.seek(0)
        msvcrt.locking(f.fileno(),msvcrt.LK_LOCK,1)
    else:
        import fcntl
        fcntl.flock(f.fileno(),fcntl.LOCK_EX)
