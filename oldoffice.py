"""The words in Word, Excel and PowerPoint files from before 2007 (.doc, .xls, .ppt), for Search.

Windows has its own reader for these (the one its search uses), so Office doesn't have to be installed. It runs in the
indexing process only: a damaged file can't disturb Lanes' window. Nothing in the file is run, and nothing is changed."""
import ctypes
from ctypes import wintypes as w

EXTS = ("doc", "xls", "ppt")
END = 0x80041700      # FILTER_E_END_OF_CHUNKS
LAST = 0x41709        # FILTER_S_LAST_TEXT


class _Prop(ctypes.Structure):
    _fields_ = [("set", ctypes.c_byte * 16), ("kind", w.ULONG), ("name", ctypes.c_void_p)]


class _Chunk(ctypes.Structure):
    _fields_ = [("id", w.ULONG), ("br", ctypes.c_int), ("flags", ctypes.c_int), ("lang", w.ULONG), ("prop", _Prop),
                ("src", w.ULONG), ("start", w.ULONG), ("n", w.ULONG)]


def _do(o, n, types, *args):
    table = ctypes.cast(ctypes.cast(o, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(table[n])(o, *args) & 0xFFFFFFFF


def read(path, most):
    """Up to `most` characters of text, or "" when Windows can't read it."""
    P = ctypes.c_void_p
    load = ctypes.windll.query.LoadIFilter
    load.argtypes, load.restype = [w.LPCWSTR, P, P], ctypes.c_long
    com = ctypes.windll.ole32.CoInitializeEx(None, 2)
    f, out, n = P(), [], 0
    try:
        if load(str(path), None, ctypes.byref(f)) or not f:
            return ""
        flags = w.ULONG()
        if _do(f, 3, (w.ULONG, w.ULONG, P, P), 1 | 2 | 4 | 8 | 16 | 32, 0, None, ctypes.byref(flags)):  # Init
            return ""
        chunk, bad = _Chunk(), 0
        while n < most and bad < 50:
            r = _do(f, 4, (P,), ctypes.byref(chunk))  # GetChunk
            if r == END:
                break
            if r:
                bad += 1
                continue
            if not chunk.flags & 1:  # not text
                continue
            if chunk.br:
                out.append("\n")
            while n < most:
                buf, size = ctypes.create_unicode_buffer(4097), w.ULONG(4096)
                r = _do(f, 5, (P, P), ctypes.byref(size), buf)  # GetText
                if r not in (0, LAST):
                    break
                out.append(buf[:min(size.value, 4096)])
                n += len(out[-1])
                if r == LAST or not out[-1]:
                    break
        return "".join(out)[:most]
    except OSError:
        return ""
    finally:
        if f:
            _do(f, 2, ())  # Release
        if com >= 0:
            ctypes.windll.ole32.CoUninitialize()
