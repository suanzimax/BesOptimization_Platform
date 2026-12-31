"""Adapter for existing BO output. Never rewrite a supplied file."""
import ctypes as c
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import hashlib
import threading

_parse=c.CDLL(str(Path(__file__).with_name('profiles.dylib'))).parse_sid4
_parse.argtypes=[c.c_char_p,c.c_size_t,c.POINTER(c.c_int)]
_parse.restype=c.c_int
_lock=threading.Lock()

def decode(data):
    values=(c.c_int*52)()
    with _lock:
        kind=_parse(data,len(data),values)
    if not kind:
        raise ValueError('文件格式不匹配或绝对值超过 17000。')
    return kind,tuple(values)

def validate(data, baseline):
    kind,values=decode(data)
    _,ref=decode(baseline)
    if kind!=1:
        raise ValueError('仅接收历史 Set-up 格式的候选。')
    if values[10:]!=ref[10:] or any(abs(x-y)>250 for x,y in zip(values[:10],ref[:10])):
        raise ValueError('相对基准超过 ±250 或后 42 维发生变化。')
    return values

def encode(values, stamp, baseline):
    """Build bytes for a confirmed vector supplied by the upstream algorithm."""
    if len(values)!=52 or not all(type(x) is int for x in values):
        raise ValueError('必须恰好 52 个整数，禁止截断。')
    if not isinstance(stamp,datetime):
        raise TypeError('需要本地时间。')
    label=stamp.strftime('%m/%d/%Y %I:%M:%S')+(' PM' if stamp.hour>=12 else ' AM')
    data=('\t'.join(map(str,values))+'\nSet-up\t'+label+'\n').encode('ascii')
    if validate(data,baseline)!=tuple(values):
        raise ValueError('回读值不一致。')
    return data

@dataclass(frozen=True)
class Target:
    data:bytes
    digest:str
    baseline_digest:str
    @classmethod
    def prepare(cls,data,baseline):
        if type(data) is not bytes or type(baseline) is not bytes:
            raise TypeError('必须提供不可变文件内容。')
        validate(data,baseline)
        return cls(data,hashlib.sha256(data).hexdigest(),hashlib.sha256(baseline).hexdigest())
