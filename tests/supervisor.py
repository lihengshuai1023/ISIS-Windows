"""Windows subprocess timeouts which don't wait forever for an inherited pipe.
Only called by the validation suite. No process outside a test job is targeted.
"""
import ctypes,subprocess,tempfile
from ctypes import wintypes as wt
k=ctypes.WinDLL('kernel32',use_last_error=True)
create=k.CreateJobObjectW
create.argtypes=(wt.LPVOID,wt.LPCWSTR)
create.restype=wt.HANDLE
assign=k.AssignProcessToJobObject
assign.argtypes=(wt.HANDLE,wt.HANDLE)
assign.restype=wt.BOOL
terminate=k.TerminateJobObject
terminate.argtypes=(wt.HANDLE,wt.UINT)
terminate.restype=wt.BOOL
close=k.CloseHandle
close.argtypes=(wt.HANDLE,)
close.restype=wt.BOOL

def run(command,cwd,env,timeout):
    # A descendant or Wine debugger may still own a copy of stdout after
    # the immediate child has exited. Avoid a pipe reader waiting for EOF.
    with tempfile.TemporaryFile(dir=env.get('TEMP',cwd)) as output:
        handle=create(None,None)
        try:
            proc=subprocess.Popen(command,cwd=cwd,env=env,stdin=subprocess.DEVNULL,
                stdout=output,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
            linked=handle and assign(handle,int(proc._handle))
            try:
                code=proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                if not linked or not terminate(handle,1):
                    try:proc.kill()
                    except OSError:pass
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:pass
                code=-10001
            # Never read beyond the child's exit snapshot even if another
            # process still has the handle. ISIS diagnostics end with the cause.
            end=output.seek(0,2)
            start=max(0,end-16*1024**2)
            output.seek(start)
            text=output.read(end-start)
            if code==-10001:text+=b'\nTIMEOUT\n'
            return code,text
        finally:
            if handle:close(handle)
