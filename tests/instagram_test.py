"""Post lookup and consent boundary. No external requests or browser profiles."""
import json, shutil, subprocess, sys, tempfile
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import MagicMock,Mock,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import fetch, siteview

post="https://www.instagram.com/p/LanesTest01/"
shared=post+"?igsh=ignored#test"
clip="https://media.cdninstagram.com/demo.mp4?token=example"
failure="This content isn't available to everyone: It can't be seen by certain audiences."
opener=Mock()
with patch.object(siteview,"opener",[opener]), patch.object(fetch,"proxied",return_value=False), \
     patch.object(fetch,"tools",return_value={"js":{},"ffmpeg":None}), \
     patch.object(fetch.dltools,"newer",return_value=("","")), patch.object(fetch,"_ask") as worker:
    worker.return_value={"ok":False,"error":fetch.plain_error("ERROR: [Instagram] LanesTest01: "+failure)}
    result=fetch.probe(shared)
    assert result["instagram"] and result["canWatch"] and "play" in result["error"]
    assert worker.call_args.args[0]["url"]==post
    opener.assert_not_called()
    assert "instagram" not in fetch.probe("https://instagram.com.example.org/p/LanesTest01/")
    with patch.object(fetch,"proxied",return_value=True):
        assert not fetch.probe(shared)["canWatch"]
        assert fetch.watch(shared)["error"]==fetch.DIRECT_ONLY
    opener.assert_not_called()
    for reason in ("copy-protected","That video is private.","bad certificate",
                   fetch.plain_error("Private video. Please sign in.", instagram=True),
                   fetch.plain_error("HTTP Error 404. Sign in", instagram=True),"unexpected error"):
        worker.return_value={"error":reason}
        assert not fetch.probe(post)["canWatch"]
    worker.return_value={"ok":True,"list":True,"items":[]}
    assert fetch.probe(post)["canWatch"]
    child = post.replace("LanesTest01", "DifferentID")
    worker.return_value={"ok":True, "list":True, "title":clip, "items":[
        {"url":clip, "title":clip, "secs":15}, {"url":child+"?igsh=private", "title":clip, "ref":clip},
        {"url":clip+"&byteend=40"}, {"url":"https://example.org/unrelated.mp4"}]}
    carousel=fetch.probe(shared)
    assert carousel["instagram"] and carousel["total"]==2 and carousel["url"]==post
    first,second=carousel["items"]
    safe = dict(first, state="done")
    fetch._post_history(safe)
    assert safe["title"] == "Instagram video 1" and safe["url"] == post
    for unsafe in (clip, "Instagram video 1?token=example", "Instagram video 12345678", None):
        assert fetch._post_label(unsafe) == "Instagram video"
    assert first["ref"]==post and first["url"]==clip and first["secs"]==15
    assert second["url"]==child and "ref" not in second
    assert "token=example" not in str([carousel["title"],first["title"],second])
    saved=dict(first,state="done",error=None)
    fetch._post_history(saved)
    assert saved["url"]==post and "token=example" not in str(saved)
    worker.return_value={"ok":True,"list":True,"items":[{"url":clip+"&byteend=40"}]}
    assert fetch.probe(shared)["canWatch"]
    worker.return_value={"ok":True,"list":False,"title":"Public video"}
    assert fetch.probe(shared)=={**worker.return_value,"url":post}
    opener.assert_not_called()
    opener.return_value={"title":"Video","url":post.replace("/p/","/reel/")+"?secret=ignored","postVideo":clip}
    got=fetch.watch(shared)
    opener.assert_called_once_with(post)
    assert got["watched"] and got["instagram"] and got["ref"]==post and got["total"]==1
    assert got["items"][0]["url"]==clip
    opts=fetch.options({"kind":"best","work":".","tools":{"ffmpeg":None,"js":{}},"ref":got["ref"]},None)
    assert opts["http_headers"]=={"Referer":post} and not any("cookie" in key for key in opts)
    for url,video in ((post.replace("LanesTest01","lanesTest01"),clip),("https://www.instagram.com/accounts/login/",clip),
                      (post,clip+"&bytestart=1"),(post,"https://fakecdninstagram.com/a.mp4"),(post,"blob:test")):
        opener.return_value={"url":url,"postVideo":video,"found":[clip]}
        result=fetch.watch(post)
        assert result.get("error") and "items" not in result
print("PASS Instagram lookup, no automatic window, explicit post, no referral leak, CDN and permission checks")

row=dict(url=clip,title="Instagram video",ref=shared,state="waiting",error=None)
fetch._post_history(row)
assert row["url"]==row["ref"]==post and "token=example" not in str(row) and row["post_source"]
bad=dict(row,post_source="broken")
fetch._post_restore(bad)
assert bad["state"]=="failed" and bad["url"]==post and not bad["resume"]
fetch._post_restore(row)
assert row["url"]==clip and row["state"]=="waiting"
done=dict(url=clip,title=clip,ref=post,state="done",error=None)
fetch._post_history(done)
assert done["url"]==post and "post_source" not in done and "token=example" not in str(done)
print("PASS Windows-protected resume address and permalink-only completed history")

jobs=[dict(id=str(i),kind="best",url=source,ref=post,state=status,file="")
      for i,(status,source) in enumerate([("failed",post), ("cancelled",post), ("failed",clip)])]
jobs[2].update(title=clip, error="Download error: "+clip)
with patch.object(fetch,"JOBS",jobs), patch.object(fetch,"_load"), patch.object(fetch,"folder",return_value=""), \
     patch.object(fetch,"tools",return_value={"js":{},"ffmpeg":None}), patch.object(fetch,"version",return_value=""), \
     patch.object(fetch,"prefs",return_value={"game":"off","limit":0}):
    public=fetch.state()["jobs"]
    assert [j.get("lookup_post",False) for j in reversed(public)]==[True,True,False]
    assert all(j["url"]==post for j in public)
    assert jobs[2]["url"]==clip
    assert public[0]["refresh_post"] and "token=example" not in str(public)
    assert "token=example" in jobs[2]["error"]
print("PASS hidden media tokens and explicit lookup after interrupted or cancelled restart")

# The real sampler must not pretend a sign-in page is the requested post.
for page in ["https://www.instagram.com/accounts/login/", ""]:
    samples=[dict(url=post,postVideo=clip), dict(url=page)]
    window=SimpleNamespace(events=SimpleNamespace(closed=SimpleNamespace(is_set=lambda: not samples)),
                           evaluate_js=lambda script: json.dumps(samples.pop(0)))
    with patch.object(siteview.time,"sleep"), patch.object(fetch,"proxied",return_value=False), \
         patch.object(siteview,"opener",[siteview.window(lambda address: window)]):
        message=fetch.watch(post)
        assert "requested post" in message["error"] and message["canWatch"] and "items" not in message
print("PASS closing on login or leaving the post clears the candidate and gives return guidance")

# Exercise the download path without calling an extractor or contacting the CDN.
worker=MagicMock()
worker.extract_info.return_value=dict(url=clip,webpage_url=clip,original_url=clip,title=clip)
worker.process_ie_result.return_value={}
job=dict(kind="best",work=".",tools={"ffmpeg":None,"js":{}},ref=shared,url=clip,title=clip,tags=True)
extractor=MagicMock()
extractor.YoutubeDL.return_value.__enter__.return_value=worker
with patch.dict(sys.modules,{"yt_dlp":extractor}),patch.object(fetch,"_say"):
    fetch._download(job,None)
media=worker.process_ie_result.call_args.args[0]
assert media["url"]==clip and media["webpage_url"]==media["original_url"]==post
assert media["title"]=="Instagram video"
print("PASS watched worker preserves transport URL and replaces export metadata with the permalink")

if shutil.which("ffmpeg") and shutil.which("ffprobe"):
    import yt_dlp
    from yt_dlp.postprocessor.ffmpeg import FFmpegMetadataPP
    with tempfile.TemporaryDirectory() as tmp:
        movie=Path(tmp)/"synthetic.mp4"
        subprocess.run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","color=s=32x32:d=0.2",
                        "-c:v","mpeg4",str(movie)],check=True,timeout=20)
        with yt_dlp.YoutubeDL({"quiet":True,"cachedir":False},auto_init=False) as ydl:
            FFmpegMetadataPP(ydl).run(dict(media,filepath=str(movie),ext="mp4"))
        tags=subprocess.check_output(["ffprobe","-v","error","-show_entries","format_tags",
                                      "-of","json",str(movie)],timeout=20)
        assert post.encode() in tags and b"token=example" not in movie.read_bytes()
    print("PASS ffprobe confirms permalink without media token in synthetic MP4")
else:
    print("SKIP synthetic metadata check requires ffmpeg and ffprobe")
