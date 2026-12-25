import os
_ROOT=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import struct,sys,collections
sys.path.insert(0,os.path.join(_ROOT,'tools','third_party','charmera-sboy'))
from or1k_inspect import decode
D=os.path.join(_ROOT,'dump','20261210-125638','')
ram=open(D+'ram-02000000.bin','rb').read(); BASE=0x2000000
N=0x70000//4
W=struct.unpack('<%dI'%N,ram[:N*4])
def sx(x,n):return (x&((1<<(n-1))-1))-(x&(1<<(n-1)))
def callers(t):
    return [BASE+i*4 for i,w in enumerate(W) if w>>26 in (0,1) and (BASE+i*4+sx(w,26)*4)&0xffffffff==t]
def func_bounds(pc):
    i=(pc-BASE)//4
    s=i
    while s>0 and W[s-1]!=0x44004800: s-=1   # after previous 'jr r9'
    e=i
    while e<N and W[e]!=0x44004800: e+=1
    return BASE+s*4,BASE+e*4
def show(a,b):
    for pc in range(a,b+4,4):
        w=W[(pc-BASE)//4]; print('  %08x: %08x  %s'%(pc,w,decode(w,pc)))
for t in [int(x,0) for x in sys.argv[1:]]:
    cs=callers(t)
    print('== callers of %#x: %s'%(t,' '.join(hex(c) for c in cs)))
    seen=set()
    for c in cs:
        a,b=func_bounds(c)
        if a in seen: continue
        seen.add(a)
        n=(b-a)//4+1
        print(' func %#x..%#x (%d insns), callers of it: %s'%(a,b,n,' '.join(hex(x) for x in callers(a)[:10])))
        if n<=30: show(a,b)
# data references (function pointers stored in tables)
    raw=struct.pack('<I',t); 
    offs=[i for i in range(0,len(ram)-3,4) if ram[i:i+4]==raw]
    print(' pointer refs in RAM:',[hex(BASE+o) for o in offs[:10]])
