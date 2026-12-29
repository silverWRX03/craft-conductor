from elib import *
w=kit.session(T); fr=Friend("try")
try:
    print(fr.join(invite(w,"test-1413"))[:25]); print(fr.opened()); print((fr.dir/"home/.craft-conductor/craft-conductor.log").exists())
finally: fr.quit(); print("alive", kit.procs(T), subprocess.run(["tasklist","/FI","IMAGENAME eq craft-conductor-windows-x64.exe","/NH"],capture_output=True,text=True,creationflags=NW).stdout)
