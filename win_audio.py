"""Narrow Windows audio topology bindings. No driver installation or private IOCTLs."""
from ctypes import (HRESULT,POINTER as P,Structure,c_uint as U,c_float as F,c_void_p,
                    sizeof,byref,wstring_at,windll)
from comtypes import IUnknown, GUID, COMMETHOD, CLSCTX_INPROC_SERVER as LOCAL
from _ctypes import COMError

def method(name,*params):
    return COMMETHOD([],HRESULT,name,*params)

def arg(t,n):
    return (["in"],t,n)

def out(t,n):
    return (["out"],P(t),n)

def skip(*names):
    # Vtable slots only. None of these placeholders is invoked.
    return [method("_unused_"+n) for n in names]

class Connector(IUnknown):
    _iid_=GUID("{9C2C4058-23F5-41DE-877A-DF3AF236A09E}")
    _methods_=skip("type","flow","connect","disconnect","connected")+[
        method("Other",out(P(IUnknown),"other")),
        *skip("id"),
        method("AdapterId",out(c_void_p,"device"))]

class Topology(IUnknown):
    _iid_=GUID("{2A07407E-6497-4A18-9787-32F79BD0D98F}")
    _methods_=[method("Count",out(U,"count")),method("ConnectorAt",arg(U,"index"),out(P(Connector),"connector"))]

class PartList(IUnknown):
    _iid_=GUID("{6DAA848C-5EB0-45CC-AEA5-998A2CDA1FFB}")
    _methods_=[method("Count",out(U,"count")),method("At",arg(U,"index"),out(P(IUnknown),"part"))]

class Part(IUnknown):
    _iid_=GUID("{AE2DE0E4-5BCA-4F2D-AA46-5D13F8FDB3A9}")
    _methods_=[*skip("name"),method("LocalId",out(U,"id")),
        *skip("global_id","type","subtype","count","control"),
        method("Incoming",out(P(PartList),"list")),
        method("Outgoing",out(P(PartList),"list")),
        *skip("topology"),
        method("Open",arg(U,"context"),arg(P(GUID),"iid"),out(P(IUnknown),"object"))]

class Loudness(IUnknown):
    _iid_=GUID("{7D8B1437-DD53-4350-9C1B-1EE2890BD938}")
    _methods_=[method("Enabled",out(U,"active")),method("Set",arg(U,"enabled"),arg(P(GUID),"context"))]

class AutoGain(IUnknown):
    _iid_=GUID("{85401FD4-6DE4-4B9D-9869-2D6753A82F3C}")
    _methods_=[method("Enabled",out(U,"active")),method("Set",arg(U,"enabled"),arg(P(GUID),"context"))]

class Level(IUnknown):
    _iid_=GUID("{C2F8E001-F205-4BC9-99BC-C13B1E048CCB}")
    _methods_=[method("Count",out(U,"channels")),
        method("Range",arg(U,"channel"),out(F,"low"),out(F,"high"),out(F,"increment")),
        method("Read",arg(U,"channel"),out(F,"gain")),
        method("Write",arg(U,"channel"),arg(F,"gain"),arg(P(GUID),"context"))]

BANDS={"Bass":GUID("{A2B1A1D9-4DB3-425D-A2B2-BD335CB3E2E5}"),
       "Midrange":GUID("{5E54B6D7-B44B-40D9-9A9E-E691D9CE6EDF}"),
       "Treble":GUID("{0A717812-694E-4907-B74B-BAFA5CFDCA7B}")}

class Property(Structure):
    _fields_=[("set",GUID),("id",U),("flags",U)]

class KsControl(IUnknown):
    _iid_=GUID("{28F54685-06FD-11D2-B27A-00A0C9223196}")
    _methods_=[method("KsProperty",arg(P(Property),"prop"),arg(U,"size"),
               arg(c_void_p,"data"),arg(U,"length"),out(U,"returned"))]

def activate(device,interface):
    return device.Activate(interface._iid_,LOCAL,None).QueryInterface(interface)

def connector(device):
    t=activate(device,Topology)
    if t.Count()!=1:
        raise ValueError("Expected one endpoint connector.")
    return t.ConnectorAt(0)

def adapter_id(device):
    ptr=connector(device).AdapterId()
    if not ptr:
        return ""
    try:
        return wstring_at(ptr)
    finally:
        windll.ole32.CoTaskMemFree(c_void_p(ptr))

def request_reconnect(adapter):
    # Windows SDK ksmedia.h: KSPROPSETID_BtAudio, ONESHOT_RECONNECT, GET
    prop=Property(GUID("{7FA06C40-B8F6-4C7E-8556-E8C33A12E54D}"),0,1)
    activate(adapter,KsControl).KsProperty(byref(prop),sizeof(prop),None,0)

def signal_path(endpoint,capture=False):
    # Follow only a unique signal path from the selected playback endpoint.
    # Stop at a mixer or selector rather than modifying some other input.
    part=connector(endpoint).Other().QueryInterface(Part)
    seen=set()
    for _ in range(40):
        local=part.LocalId()
        if local in seen:
            break
        seen.add(local)
        yield local,part
        try:
            parts=part.Outgoing() if capture else part.Incoming()
            if not parts or parts.Count()!=1:
                break
            part=parts.At(0).QueryInterface(Part)
        except COMError:
            break

def hardware_toggle(endpoint,capture):
    interface=AutoGain if capture else Loudness
    for node,part in signal_path(endpoint,capture):
        try:
            raw=part.Open(LOCAL,byref(interface._iid_))
            if raw:
                return node,raw.QueryInterface(interface)
        except COMError:
            continue

def tone_controls(endpoint):
    controls={}
    for local,part in signal_path(endpoint):
        for label,iid in BANDS.items():
            if label in controls:
                continue
            try:
                raw=part.Open(LOCAL,byref(iid))
                if raw:
                    controls[label]=(local,raw.QueryInterface(Level))
            except COMError:
                continue
    return controls
