"""python suspend.py suspend|resume <pid>...: NtSuspendProcess / NtResumeProcess."""
import ctypes, sys
k, nt = ctypes.windll.kernel32, ctypes.windll.ntdll
for pid in map(int, sys.argv[2:]):
    h = k.OpenProcess(0x0800, False, pid)  # PROCESS_SUSPEND_RESUME
    if not h:
        print(pid, "can't open"); continue
    r = (nt.NtSuspendProcess if sys.argv[1] == "suspend" else nt.NtResumeProcess)(h)
    k.CloseHandle(h); print(pid, sys.argv[1], "status", r)
