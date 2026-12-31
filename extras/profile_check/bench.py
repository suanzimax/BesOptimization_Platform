"""Tests touch only a temporary local file, loopback and read-only project data."""
from datetime import datetime
from http.client import HTTPConnection
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
import sys,os,time,threading
from profiles import Target,decode,encode
from delivery import server
from receipt import Receipt

folder=Path.home()/'Desktop/桌面本地保护_20260622/shiyan/DM/code'
files=[p.read_bytes() for p in sorted((folder/'config').glob('20260618_*.txt'))]
assert len(files)==33
baseline=(folder/'00102.txt').read_bytes()
def ms():return time.perf_counter_ns()/1e6
def report(label,times):
    v=sorted(times)
    print(f'{label}: n={len(v)}, P50={median(v):.4f}, P95={v[int(.95*len(v))-1]:.4f}, P99={v[int(.99*len(v))-1]:.4f}, max={max(v):.4f} ms')
def reject(func,*args):
    try:func(*args)
    except ValueError:return
    raise AssertionError('unexpected acceptance')
def payload(i):
    raw=files[i%len(files)]
    values=decode(raw)[1]
    date=datetime.strptime(raw.splitlines()[1].split(b'\t')[1].decode(),'%m/%d/%Y %I:%M:%S %p')
    return raw,values,date
cases=[payload(i) for i in range(33)]
cpu=[];io=[];http=[]
for i in range(33000):
    raw,v,d=cases[i%33]
    t=ms()
    result=encode(v,d,baseline)
    target=Target.prepare(result,baseline)
    cpu.append(ms()-t)
    assert result==raw
report('encode + reference check + prepare',cpu)
for raw,v,d in cases:
    reject(encode, v[:-1],d,baseline)
    reject(encode, [float(v[0])]+list(v[1:]),d,baseline)
    reject(encode, list(v[:51])+[v[51]+1],d,baseline)
    reject(encode, [decode(baseline)[1][0]+251]+list(v[1:]),d,baseline)
    reject(Target.prepare,raw[:-1],baseline)
    reject(Target.prepare,raw+b'\n',baseline)
    reject(Target.prepare,baseline,baseline)
    target=Target.prepare(raw,baseline)
    r=Receipt(target)
    reject(r.plan_checked,r.job,target.digest)
    r.sent()
    reject(r.readback,'old_job',raw)
    reject(r.readback,r.job,raw[:-1])
    r.readback(r.job,raw)
    reject(r.apply_pending,r.job,target.digest)
    r.plan_checked(r.job,target.digest)
    r.apply_pending(r.job,target.digest)
    reject(r.apply_pending,r.job,target.digest)
    reject(r.confirmed_by_operator,r.job,target.digest,v[:-1])
    r.uncertain()
    reject(r.confirmed_by_operator,r.job,target.digest,v)
    assert r.state=='review_required'
print('negative cases passed:',14*len(cases))
with TemporaryDirectory() as td:
    p=Path(td)/'file.txt'
    for i in range(3300):
        raw=files[i%33]
        start=ms()
        p.write_bytes(raw)
        result=p.read_bytes()
        io.append(ms()-start)
        assert result==raw
    report('temporary write + read (cached)',io)
    for j,raw in enumerate(files):
        with server(('127.0.0.1',0),'127.0.0.1','test.txt',raw,'/check') as srv:
            thread=threading.Thread(target=lambda:srv.serve_forever(poll_interval=.002),daemon=True)
            thread.start()
            try:
                for i in range(32):
                    r=Receipt(Target.prepare(raw,baseline))
                    start=ms()
                    with_connection=HTTPConnection(*srv.server_address,timeout=3)
                    try:
                        with_connection.request('GET','/check' if i<30 else '/wrong')
                        response=with_connection.getresponse()
                        b=response.read()
                        if i>=30:
                            assert response.status==404 and raw not in b
                            continue
                        assert response.status==200
                        r.sent()
                        p.write_bytes(b)
                        r.readback(r.job,p.read_bytes())
                        assert r.state=='bytes_verified'
                        http.append(ms()-start)
                    finally:with_connection.close()
            finally:
                srv.shutdown()
                thread.join(2)
            assert srv.events==30
report('loopback HTTP + write + reopen + SHA-256',http)
print('wrong path rejected',len(files)*2)
