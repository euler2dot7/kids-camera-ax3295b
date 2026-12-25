import os
_ROOT=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import struct,sys,re
sys.path.insert(0,os.path.join(_ROOT,'tools','third_party','charmera-sboy'))
from or1k_inspect import decode
ram=open(os.path.join(_ROOT,'dump','20261210-125638','ram-02000000.bin'),'rb').read(); BASE=0x2000000
N=0x70000//4; W=struct.unpack('<%dI'%N,ram[:N*4])
def sx(x,n):return (x&((1<<(n-1))-1))-(x&(1<<(n-1)))
def cstr(a):
    o=a-BASE
    if not (0<=o<len(ram)): return None
    e=ram.find(b'\0',o); s=ram[o:e]
    return s.decode('latin1') if 3<=len(s)<80 and all(32<=c<127 or c in (10,13) for c in s) else None
def xrefs(addr):
    hi,lo=addr>>16,addr&0xffff; out=[]
    for i,w in enumerate(W):
        if w>>26==0x2a and (w&0xffff)==lo:
            d=(w>>21)&31
            for j in range(i-1,max(i-8,-1),-1):
                v=W[j]
                if v>>26==6 and ((v>>21)&31)==d and (v&0xffff)==hi: out.append(BASE+i*4); break
    return out
def bounds(pc):
    i=(pc-BASE)//4; s=i
    while s>0 and W[s-1]!=0x44004800: s-=1
    e=i
    while e<N and W[e]!=0x44004800: e+=1
    return BASE+s*4,BASE+e*4
def annotate(a,b):
    regs={}
    for pc in range(a,b+4,4):
        w=W[(pc-BASE)//4]; op=w>>26; d=(w>>21)&31; ra=(w>>16)&31; k=w&0xffff; note=''
        if op==6: regs[d]=k<<16
        elif op==0x2a and ra==d and d in regs:
            v=regs[d]|k; s=cstr(v); note='   ; =%#x%s'%(v,' "%s"'%s.replace('\n','\\n') if s else '')
        print('%08x: %s%s'%(pc,decode(w,pc),note))
if __name__=='__main__':
    if sys.argv[1]=='x':
        for a in sys.argv[2:]:
            a=int(a,0); xs=xrefs(a); print(hex(a),repr(cstr(a)),'xrefs:',[hex(x)+' in '+hex(bounds(x)[0]) for x in xs])
    else:
        a,b=int(sys.argv[2],0),int(sys.argv[3],0); annotate(a,b)
