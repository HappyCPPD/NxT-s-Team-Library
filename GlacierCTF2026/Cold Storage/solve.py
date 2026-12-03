import subprocess, sys, re, time, urllib.request, urllib.parse, ssl, threading

CTX = ssl.create_default_context(); CTX.check_hostname=False; CTX.verify_mode=ssl.CERT_NONE
HOST="challs.glacierctf.com"; PORT="13379"

def boot():
    p = subprocess.Popen(["nc",HOST,PORT], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    p.stdin.write(b"\n"); p.stdin.flush()
    url=None; t0=time.time()
    while time.time()-t0<40:
        line=p.stdout.readline().decode(errors='replace').strip()
        if line: print("LAUNCH>",line,flush=True)
        m=re.search(r'https://[0-9a-f]+\.cold-storage\.web\.glacierctf\.com',line)
        if m: url=m.group(0); break
    return p,url

def get(url):
    req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0'})
    with urllib.request.urlopen(req,timeout=15,context=CTX) as r: return r.read().decode()

def post(url,fields):
    data=urllib.parse.urlencode(fields).encode()
    req=urllib.request.Request(url,data=data,headers={'User-Agent':'Mozilla/5.0','Content-Type':'application/x-www-form-urlencoded'})
    try:
        with urllib.request.urlopen(req,timeout=15,context=CTX) as r: return r.status,r.read().decode()
    except urllib.error.HTTPError as e: return e.code,e.read().decode()

# ---- GF(2^128) GCM field ----
def gmul(x,y):
    R=0xE1000000000000000000000000000000
    z=0; v=x
    for i in range(128):
        if (y>>(127-i))&1: z^=v
        if v&1: v=(v>>1)^R
        else: v>>=1
    return z
ONE=0x80000000000000000000000000000000
def gpow(x,e):
    r=ONE
    while e:
        if e&1: r=gmul(r,x)
        x=gmul(x,x); e>>=1
    return r
def ginv(x): return gpow(x,(1<<128)-2)
def ghash(H, cblocks, aadlen_bits=0, clen_bits=256):
    y=0
    for b in cblocks: y=gmul(y^b,H)
    L=((aadlen_bits & ((1<<64)-1))<<64) | (clen_bits & ((1<<64)-1))
    y=gmul(y^L,H)
    return y
def xor(a,b): return bytes(x^y for x,y in zip(a,b))
def enc(classification,sample): return (classification.ljust(10)+"|"+sample.ljust(21)).encode()

def get_retry(url, path, tries=40, delay=2):
    last=""
    for i in range(tries):
        try:
            last=get(url+path)
            if last: return last
        except Exception as e:
            sys.stderr.write("get %s retry %d %s\n"%(path,i,e))
        time.sleep(delay)
    return last

def post_retry(url, fields, tries=5, delay=2):
    st,body=0,""
    for i in range(tries):
        try:
            st,body=post(url,fields)
            if body: return st,body
        except Exception as e:
            sys.stderr.write("post retry %d %s\n"%(i,e))
        time.sleep(delay)
    return st,body

def main():
    p,url=boot()
    print("URL:",url,flush=True)
    print("ctx:",get_retry(url,'/api/context'),flush=True)
    arch=get_retry(url,'/archive')
    recs=[]
    for k,v in urllib.parse.parse_qsl(arch):
        if k=='recorded': recs.append({})
        recs[-1][k]=v
    print("records:",len(recs),flush=True)
    target=None
    for r in recs:
        if r['recorded'].endswith(':59Z'): target=r; break
    if not target:
        print("NO :59 record. seconds present:",sorted({r['recorded'][17:19] for r in recs}),flush=True); return
    print("target:",target['recorded'],target['sample'],flush=True)

    recorded1=target['recorded']
    recorded2=recorded1[:-3]+"60Z"   # same Temporal instant (leap second -> :59)
    sample2=target['sample'][:5]     # make first plaintext block identical (Da=0)

    P1=enc("open",target['sample'])
    C1=bytes.fromhex(target['ciphertext']); T1=bytes.fromhex(target['tag'])
    KS=xor(C1,P1)

    st,body=post_retry(url+'/api/import',{'recorded':recorded2,'sample':sample2})
    print("import",st,body,flush=True)
    imp=dict(urllib.parse.parse_qsl(body))
    P2=enc("open",sample2)
    C2=bytes.fromhex(imp['ciphertext']); T2=bytes.fromhex(imp['tag'])
    assert xor(C2,P2)==KS, "nonce reuse not achieved"
    print("NONCE REUSE CONFIRMED (keystreams match)",flush=True)

    Da=int.from_bytes(C1[0:16],'big')^int.from_bytes(C2[0:16],'big')
    Db=int.from_bytes(C1[16:32],'big')^int.from_bytes(C2[16:32],'big')
    R=int.from_bytes(T1,'big')^int.from_bytes(T2,'big')
    print("Da=0?",Da==0,flush=True)
    # T1^T2 = Da*H^3 ^ Db*H^2 ; with Da=0 -> H^2 = R/Db
    H2=gmul(R,ginv(Db))
    H=gpow(H2,1<<127)   # sqrt in GF(2^128)
    assert gmul(H,H)==H2
    print("H recovered",hex(H),flush=True)

    c1a=int.from_bytes(C1[0:16],'big'); c1b=int.from_bytes(C1[16:32],'big')
    g1=ghash(H,[c1a,c1b]); E=int.from_bytes(T1,'big')^g1
    c2a=int.from_bytes(C2[0:16],'big'); c2b=int.from_bytes(C2[16:32],'big')
    g2=ghash(H,[c2a,c2b])
    assert E==(int.from_bytes(T2,'big')^g2), "H check failed"
    print("H verified against 2nd pair",flush=True)

    P3=enc("restricted","Ice-VII")
    C3=xor(P3,KS)
    c3a=int.from_bytes(C3[0:16],'big'); c3b=int.from_bytes(C3[16:32],'big')
    T3=(E^ghash(H,[c3a,c3b])).to_bytes(16,'big')
    print("forged C3",C3.hex(),flush=True)
    print("forged T3", T3.hex(), flush=True)

    st,body=post_retry(url+'/api/open',{'recorded':recorded1,'ciphertext':C3.hex(),'tag':T3.hex()},tries=6)
    print("OPEN",st,"len",len(body),body,flush=True)

if __name__=='__main__':
    main()
