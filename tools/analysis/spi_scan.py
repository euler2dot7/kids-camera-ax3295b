import os
_ROOT=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import struct,sys,collections
sys.path.insert(0,os.path.join(_ROOT,'tools','third_party','charmera-sboy'))
from or1k_inspect import decode
D=os.path.join(_ROOT,'dump','20261210-125638','')
ram=open(D+'ram-02000000.bin','rb').read(); BASE=0x2000000
CODE_END=0x70000
W=struct.unpack('<%dI'%(CODE_END//4),ram[:CODE_END])
def sx(x,n):return (x&((1<<(n-1))-1))-(x&(1<<(n-1)))
# jal targets
calls=collections.defaultdict(list)
for i,w in enumerate(W):
    if w>>26==1:
        calls[(BASE+i*4+sx(w,26)*4)&0xffffffff].append(BASE+i*4)
def li_before(i,reg,back=6):
    # find 'addi reg,r0,K' or 'ori reg,r0,K' within `back` insns before index i
    for j in range(i-1,max(i-back,0)-1,-1):
        w=W[j];op=w>>26;d=(w>>21)&31;a=(w>>16)&31
        if op in(0x27,0x2a) and d==reg and a==0: return w&0xffff
        if op in (0,1,0x11,0x12): break
    return None
# candidate SPI byte primitives: functions called with r3 = 0x9f somewhere
cand=collections.Counter()
for tgt,sites in calls.items():
    for s in sites:
        i=(s-BASE)//4
        v=li_before(i,3)
        # also check the insn right after jal? (no delay slot)
        if v==0x9f: cand[tgt]+=1
print('funcs called with r3=0x9f:',[(hex(t),n) for t,n in cand.items()])
for t in cand:
    vals=collections.defaultdict(list)
    for s in calls[t]:
        v=li_before((s-BASE)//4,3)
        vals[v].append(hex(s))
    print(hex(t),'callers by r3 const:')
    for v,ss in sorted(vals.items(),key=lambda x:(x[0] is None,x[0])):
        print('   r3=%s : %s'%(hex(v) if v is not None else '?',' '.join(ss[:12])))
