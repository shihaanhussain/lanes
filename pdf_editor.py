"""On-demand PDF forms. No paths, document contents or field values in process arguments."""
import base64
import json
import os
import subprocess
import sys
import threading

LIMIT = 8 * 1024 * 1024
MAX_REQUEST = 13 * 1024 * 1024
_lock = threading.Lock()
_RENDER = r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Data.Pdf.PdfDocument,Windows.Data.Pdf,ContentType=WindowsRuntime]
$methods=[System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 }
$m=($methods | Where-Object {$_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0]
$n=($methods | Where-Object {$_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction'})[0]
$source=[IO.MemoryStream]::new()
[Console]::OpenStandardInput().CopyTo($source)
$source.Position=0
$pdf=[IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($source)
$load=[Windows.Data.Pdf.PdfDocument]::LoadFromStreamAsync($pdf)
$task=$m.MakeGenericMethod([Windows.Data.Pdf.PdfDocument]).Invoke($null,@($load))
$task.Wait()
$page=$task.Result.GetPage([uint32]$env:LANES_PDF_PAGE)
# Windows may scale requested dimensions by the desktop DPI. Measure the
# actual PNG with a small render before allocating the full preview.
function New-PagePreview([double]$edge) {
    $stream=[IO.MemoryStream]::new()
    $output=[IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($stream)
    $options=[Windows.Data.Pdf.PdfPageRenderOptions]::new()
    $scale=$edge/[Math]::Max($page.Size.Width,$page.Size.Height)
    $options.DestinationWidth=[uint32][Math]::Max(1.0,[Math]::Round($page.Size.Width*$scale))
    $options.DestinationHeight=[uint32][Math]::Max(1.0,[Math]::Round($page.Size.Height*$scale))
    $n.Invoke($null,@($page.RenderToStreamAsync($output,$options))).Wait()
    return $stream
}
$probe=New-PagePreview 100
$header=$probe.ToArray()
$probe.Dispose()
$width=[Net.IPAddress]::NetworkToHostOrder([BitConverter]::ToInt32($header,16))
$height=[Net.IPAddress]::NetworkToHostOrder([BitConverter]::ToInt32($header,20))
$actual=[Math]::Max($width,$height)
if ($actual -lt 100 -or $actual -gt 500) {throw 'Unsupported render scale'}
$target=New-PagePreview ([Math]::Floor(140000/$actual))
if($target.Length -gt 8388608){throw 'Large preview'}
$target.Position=0
$target.CopyTo([Console]::OpenStandardOutput())
$page.Dispose()
"""

class RequestError(ValueError):
    pass


def _limit_worker():
    """Bound this disposable Windows worker and its child renderer before parsing."""
    import ctypes as c
    from ctypes import wintypes as w
    class Basic(c.Structure):
        _fields_ = [("process_time", c.c_int64), ("job_time", c.c_int64),
                    ("flags", w.DWORD), ("min_ws", c.c_size_t), ("max_ws", c.c_size_t),
                    ("active", w.DWORD), ("affinity", c.c_size_t),
                    ("priority", w.DWORD), ("scheduling", w.DWORD)]
    class Limits(c.Structure):
        _fields_ = [("basic", Basic), ("io", c.c_uint64*6), ("process", c.c_size_t),
                    ("job", c.c_size_t), ("peak_process", c.c_size_t), ("peak_job", c.c_size_t)]
    k=c.WinDLL("kernel32",use_last_error=True)
    k.CreateJobObjectW.restype=w.HANDLE
    k.GetCurrentProcess.restype=w.HANDLE
    k.SetInformationJobObject.argtypes=[w.HANDLE,c.c_int,c.c_void_p,w.DWORD]
    k.AssignProcessToJobObject.argtypes=[w.HANDLE,w.HANDLE]
    job=k.CreateJobObjectW(None,None)
    limits=Limits()
    limits.basic.flags=0x100 | 0x2000  # PROCESS_MEMORY and KILL_ON_JOB_CLOSE
    limits.process=512*1024*1024
    # Keep the only job handle open for this worker's lifetime.
    if not (job and k.SetInformationJobObject(job,9,c.byref(limits),c.sizeof(limits))
            and k.AssignProcessToJobObject(job,k.GetCurrentProcess())):
        raise RequestError("Windows could not isolate the PDF operation.")


def _render(raw, page):
    ps = os.path.join(os.environ["SystemRoot"], "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    env = {k:v for k,v in os.environ.items() if k.upper() != "PSMODULEPATH"}
    env["LANES_PDF_PAGE"] = str(page)
    result = subprocess.run([ps, "-NoProfile", "-NonInteractive", "-Command", _RENDER],
        env=env, input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=15,
        creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode or not result.stdout.startswith(b"\x89PNG\r\n\x1a\n") or len(result.stdout)>LIMIT:
        raise RequestError("Windows could not preview this PDF.")
    return "data:image/png;base64," + base64.b64encode(result.stdout).decode("ascii")


def _process(action, options, encoded):
    from pdf_forms import inspect_pdf, fill_pdf
    data = base64.b64decode(encoded, validate=True)
    if not data or len(data)>LIMIT:
        raise RequestError("Select a PDF up to 8 MiB.")
    if action == "fill":
        result = fill_pdf(data, options.get("values"), options.get("mark"))
        if not result or len(result)>LIMIT:
            raise RequestError("The resulting PDF exceeds 8 MiB.")
        return {"data":base64.b64encode(result).decode("ascii")}
    if action == "text":
        from pdf_forms import _reader, _inspect
        reader = _reader(data)
        info = _inspect(reader)[0]
    else:
        info = inspect_pdf(data)
    if action == "inspect":
        return info
    page = options.get("page")
    if type(page) is not int or not 0 <= page < len(info["pages"]):
        raise RequestError("Select a page in this PDF.")
    if action == "text":
        text = reader.pages[page].extract_text()
        if not isinstance(text, str) or len(text) > 12000:
            raise RequestError("This page exceeds the 12,000-character text comparison limit.")
        return {"text": text}
    return {"image": _render(data,page)}


def worker_main():
    from pdf_forms import _Refusal
    try:
        _limit_worker()
        raw = sys.stdin.buffer.read(MAX_REQUEST+1)
        if len(raw)>MAX_REQUEST:
            raise RequestError("PDF request too large.")
        result = _process(*json.loads(raw))
    except (subprocess.TimeoutExpired, TimeoutError):
        result = {"error":"Windows PDF preview timed out. Retry when the PC is less busy."}
    except (RequestError, _Refusal) as exc:
        result = {"error":str(exc)[:180]}
    except Exception:
        result = {"error":"Cannot process this PDF. Try an unsigned, unencrypted document."}
    sys.stdout.buffer.write(json.dumps(result,ensure_ascii=True,allow_nan=False).encode("ascii"))


def run(action, options, encoded):
    if (action not in ("inspect","preview","fill","text") or not isinstance(options,dict)
            or not isinstance(encoded,str) or len(encoded)>4*((LIMIT+2)//3)):
        return {"error":"Choose a PDF up to 8 MiB and a supported action."}
    if not _lock.acquire(blocking=False):
        return {"error":"Another PDF operation is running. Try again after it finishes."}
    try:
        if len(json.dumps(options,allow_nan=False))>512*1024:
            return {"error":"The form data is too large."}
        payload=json.dumps([action,options,encoded],ensure_ascii=True).encode("ascii")
        if len(payload)>MAX_REQUEST:
            return {"error":"The PDF request is too large."}
        cmd=[sys.executable,"--pdf-editor"] if getattr(sys,"frozen",False) else [sys.executable,"-B","-s",os.path.abspath(__file__)]
        result=subprocess.run(cmd,input=payload,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                              creationflags=subprocess.CREATE_NO_WINDOW,timeout=25)
        if not result.returncode and len(result.stdout)<=MAX_REQUEST:
            reply=json.loads(result.stdout)
            if isinstance(reply,dict):
                return reply
    except subprocess.TimeoutExpired:
        return {"error":"The PDF operation timed out. Try a smaller document."}
    except (ValueError,TypeError,RecursionError,OSError):
        pass
    finally:
        _lock.release()
    return {"error":"The PDF operation failed. Try a smaller supported document."}


if __name__ == "__main__":
    worker_main()
