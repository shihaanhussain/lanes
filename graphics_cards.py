"""Read adapter identities with DXGI and join them to the same Windows counter instance."""
import ctypes as c
import re,uuid,time,threading,math,os

class Description(c.Structure):
    _fields_=[("name",c.c_wchar*128),("vendor",c.c_uint32),("device",c.c_uint32),
              ("subsystem",c.c_uint32),("revision",c.c_uint32),
              ("dedicated",c.c_size_t),("system",c.c_size_t),("shared",c.c_size_t),
              ("low",c.c_uint32),("high",c.c_uint32),("flags",c.c_uint32)]

def invoke(ptr,index,*args):
    table=c.cast(ptr,c.POINTER(c.POINTER(c.c_void_p))).contents
    fn=c.WINFUNCTYPE(c.c_int32,c.c_void_p,*(type(x) for x in args))(table[index])
    return fn(ptr,*args)

def enumerate_adapters():
    lib=c.WinDLL(os.path.join(os.environ["SystemRoot"],"System32","dxgi.dll"))
    iid=c.create_string_buffer(uuid.UUID("770aae78-f26f-4dba-a829-253c83d1b387").bytes_le)
    factory=c.c_void_p()
    rows=[]
    if lib.CreateDXGIFactory1(iid,c.byref(factory))!=0 or not factory:
        return []
    try:
        for i in range(32):
            adapter=c.c_void_p()
            if invoke(factory,12,c.c_uint(i),c.pointer(adapter))!=0 or not adapter:
                break
            try:
                d=Description()
                if invoke(adapter,10,c.pointer(d))!=0 or d.flags&3:
                    continue
                key=f"0x{d.high:08x}_0x{d.low:08x}"
                identity=f"{d.vendor:04x}:{d.device:04x}:{d.subsystem:08x}"
                vendor={0x10de:"NVIDIA",0x1002:"AMD",0x8086:"Intel"}.get(d.vendor,"Other")
                rows.append(dict(name=d.name.strip(),vendor=vendor,luid=key,identity=identity,
                            total=d.dedicated/2**30,shared=d.shared/2**30))
            finally:
                invoke(adapter,2)
    finally:
        invoke(factory,2)
    return rows

_cache=(0,[])
_guard=threading.Lock()

def adapters(force=False):
    global _cache
    with _guard:
        if force or not _cache[0] or time.monotonic()-_cache[0]>15:
            try:
                _cache=(time.monotonic(),enumerate_adapters())
            except (OSError,AttributeError,ValueError):
                _cache=(time.monotonic(),[])
        return _cache[1]

def parse_key(instance):
    found=re.search(r"(?:^|_)luid_(0x[\da-f]{8}_0x[\da-f]{8})_phys_\d+",instance,re.I)
    return found[1].lower() if found else ""

def combine(cards,data):
    memory={}
    engines={}
    for name,used in data.get("vram",{}).items():
        if math.isfinite(used) and used>=0:
            memory.setdefault(parse_key(name),[]).append(used/2**30)
    for name,value in data.get("engine",{}).items():
        eng=re.search(r"_eng_(\d+)_engtype_",name)
        if eng and math.isfinite(value) and value>=0:
            local=engines.setdefault(parse_key(name),{})
            local[eng[1]]=local.get(eng[1],0)+value
    out=[]
    for card in cards:
        key=card["luid"]
        readings=memory.get(key,[])
        used=readings[0] if len(readings)==1 else None
        total=card["total"]
        valid=used is not None and total>0 and used<=total
        unique=sum(other["identity"]==card["identity"] for other in cards)==1
        out.append(dict(card,used=used if valid else None,
            free=math.floor((total-used)*100)/100 if valid else None,selectable=bool(valid and unique),
            load=min(100,round(max(engines[key].values()))) if key in engines else None))
    return out

def readings(force=False):
    import hw
    return combine(adapters(force),hw._read("vram", "engine"))

def available(identity):
    for v in readings():
        if v["identity"]==identity and v["selectable"]:
            return dict(name=v["name"],total=v["total"],free=v["free"])
