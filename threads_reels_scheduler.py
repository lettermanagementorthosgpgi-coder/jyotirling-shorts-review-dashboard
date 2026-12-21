import base64, io, json, os, re, time, urllib.error, urllib.parse, urllib.request, zipfile
from datetime import datetime, timezone
API="https://api.github.com"
REPO=os.environ["GITHUB_REPOSITORY"]
TOKEN=os.environ["GH_TOKEN"]
SOURCE=os.getenv("SOURCE_REPOSITORY","lettermanagementorthosgpgi-coder/jyotirlingshivmathlive")
SOURCE_TOKEN=os.getenv("SOURCE_REPOSITORY_TOKEN","")
THREADS_TOKEN=os.environ["THREADS_ACCESS_TOKEN"]
QUEUE="threads_queue/queue.json"
MAX_ZIP=250*1024*1024
MAX_VIDEO=150*1024*1024

def req(url, method="GET", payload=None, headers=None, raw=False, timeout=300):
    h={"User-Agent":"Jyotirling-Threads-Scheduler","Accept":"application/vnd.github+json","Authorization":"Bearer "+TOKEN,"X-GitHub-Api-Version":"2022-11-28"}
    if headers: h.update(headers)
    data=payload
    if isinstance(payload,(dict,list)):
        data=json.dumps(payload,ensure_ascii=False).encode()
        h["Content-Type"]="application/json"
    q=urllib.request.Request(url,data=data,method=method,headers=h)
    try:
        with urllib.request.urlopen(q,timeout=timeout) as r:
            b=r.read()
            if raw:return b,dict(r.headers)
            return json.loads(b.decode()) if b else {}
    except urllib.error.HTTPError as e:
        detail=e.read().decode(errors="replace")[:1200]
        raise RuntimeError(f"HTTP {e.code}: {detail}") from e

def api(path,method="GET",payload=None):
    return req(API+path,method,payload)

def source_headers():
    h={"User-Agent":"Jyotirling-Threads-Scheduler","Accept":"application/vnd.github+json"}
    if SOURCE_TOKEN:h["Authorization"]="Bearer "+SOURCE_TOKEN
    return h

def source_json(url):
    request=urllib.request.Request(url,headers=source_headers())
    try:
        with urllib.request.urlopen(request,timeout=90) as r:return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:raise RuntimeError("Source release API error: "+e.read().decode(errors="replace")[:700])

def extract_video(item):
    tag=urllib.parse.quote(str(item["release_tag"]),safe="")
    rel=source_json(f"{API}/repos/{SOURCE}/releases/tags/{tag}")
    assets=rel.get("assets",[])
    asset=next((x for x in assets if int(x.get("id",-1))==int(item.get("asset_id",-1))),None)
    if not asset:
        asset_name=str(item.get("asset_name") or "").strip()
        if not asset_name or "/" in asset_name or "\\" in asset_name or not asset_name.lower().endswith(".zip"):
            raise RuntimeError("Selected ZIP not found by asset_id, and Queue has no safe exact asset_name fallback.")
        matches=[x for x in assets if x.get("name")==asset_name]
        if len(matches)!=1:
            raise RuntimeError(f"Selected ZIP lookup failed: asset_id={item.get('asset_id')}, asset_name={asset_name!r}, exact_name_matches={len(matches)}.")
        asset=matches[0]
    request=urllib.request.Request(asset["url"],headers={**source_headers(),"Accept":"application/octet-stream"})
    with urllib.request.urlopen(request,timeout=300) as r: blob=r.read(MAX_ZIP+1)
    if len(blob)>MAX_ZIP:raise RuntimeError("ZIP exceeds 250 MB safety limit.")
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        names=[]
        for info in z.infolist():
            n=info.filename.replace("\\","/")
            if n.startswith("/") or ".." in n.split("/"):raise RuntimeError("Unsafe ZIP path rejected.")
            if info.file_size>MAX_VIDEO:raise RuntimeError("ZIP member exceeds 150 MB.")
            if not info.is_dir():names.append(n)
        metas=[n for n in names if n.lower().endswith("_metadata.json")]
        if len(metas)!=1:raise RuntimeError("Package must contain exactly one *_metadata.json.")
        meta=json.loads(z.read(metas[0]).decode("utf-8-sig"))
        name=str(meta.get("video_file","")).replace("\\","/")
        if name not in names or not name.lower().endswith(".mp4"):raise RuntimeError("Metadata video_file does not identify an MP4.")
        video=z.read(name)
        if not video or len(video)>MAX_VIDEO:raise RuntimeError("MP4 empty or over 150 MB.")
        return video,meta

def make_public_video(video, item):
    stamp=str(int(time.time()))
    tag="threads-temp-"+stamp+"-"+str(item.get("asset_id","asset"))
    release=api(f"/repos/{REPO}/releases","POST",{"tag_name":tag,"name":"Temporary Threads media (auto-cleaned)","draft":False,"prerelease":True})
    rid=release["id"]
    upload=release["upload_url"].split("{",1)[0]+"?name="+urllib.parse.quote("threads-video-"+stamp+".mp4")
    try:
        data=req(upload,"POST",video,{"Content-Type":"video/mp4","Accept":"application/vnd.github+json"},timeout=300)
        return data["browser_download_url"],rid,tag,data["id"]
    except Exception:
        try:api(f"/repos/{REPO}/releases/{rid}","DELETE")
        except Exception:pass
        raise

def cleanup_public_video(rid,tag):
    try:api(f"/repos/{REPO}/releases/{rid}","DELETE")
    except Exception as e:print("Temporary release cleanup warning:",str(e)[:250])
    try:api(f"/repos/{REPO}/git/refs/tags/{urllib.parse.quote(tag,safe='')}","DELETE")
    except Exception as e:print("Temporary tag cleanup warning:",str(e)[:250])

def threads_call(path,method="POST",params=None):
    url="https://graph.threads.net/v1.0/"+path
    data=urllib.parse.urlencode(params or {}).encode() if method=="POST" else None
    if method=="GET" and params:url+="?"+urllib.parse.urlencode(params)
    h={"Authorization":"Bearer "+THREADS_TOKEN,"User-Agent":"Jyotirling-Threads-Scheduler"}
    if method=="POST":h["Content-Type"]="application/x-www-form-urlencoded"
    q=urllib.request.Request(url,data=data,method=method,headers=h)
    try:
        with urllib.request.urlopen(q,timeout=90) as r:return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:raise RuntimeError("Threads API HTTP "+str(e.code)+": "+e.read().decode(errors="replace")[:1000])

def caption_for(item,meta):
    text=str(item.get("description") or meta.get("description") or "").strip()
    tags=meta.get("hashtags") or meta.get("hash_tags") or []
    if isinstance(tags,str):tags=re.findall(r"#[^\s,;]+|[^,;\n]+",tags)
    if isinstance(tags,list):
        have={x.casefold() for x in re.findall(r"#[^\s#]+",text)}
        for t in tags:
            t="#"+re.sub(r"\s+","",str(t).strip().lstrip("#"))
            if len(t)>1 and t.casefold() not in have:text=(text+" "+t).strip();have.add(t.casefold())
    # Threads post text limit is 500 UTF-8 bytes; trim only at a character boundary.
    out=""
    for ch in text:
        if len((out+ch).encode("utf-8"))>500:break
        out+=ch
    return out

def publish(item):
    video,meta=extract_video(item)
    public_url=rid=tag=None
    try:
        public_url,rid,tag,asset_id=make_public_video(video,item)
        text=caption_for(item,meta)
        data=threads_call("me/threads","POST",{"media_type":"VIDEO","video_url":public_url,"text":text})
        cid=data.get("id")
        if not cid:raise RuntimeError("Threads did not return a media container ID.")
        deadline=time.time()+900
        status=""
        while time.time()<deadline:
            state=threads_call(cid,"GET",{"fields":"status,error_message"})
            status=str(state.get("status","")).upper()
            if status=="FINISHED":break
            if status in ("ERROR","EXPIRED"):raise RuntimeError("Threads video processing "+status+": "+str(state.get("error_message",""))[:500])
            time.sleep(15)
        if status!="FINISHED":raise RuntimeError("Threads video processing did not finish within 15 minutes.")
        posted=threads_call("me/threads_publish","POST",{"creation_id":cid})
        pid=posted.get("id")
        if not pid:raise RuntimeError("Threads did not confirm a published post ID.")
        return {"threads_post_id":str(pid),"message":"Threads API confirmed the video post."}
    finally:
        if rid and tag:cleanup_public_video(rid,tag)

def load_queue():
    d=api(f"/repos/{REPO}/contents/{QUEUE}")
    q=json.loads(base64.b64decode(d["content"]).decode())
    if not isinstance(q.get("queue"),list):raise RuntimeError("Threads queue format must be {queue:[...]}.")
    return q

def key(x):
    return str(x.get("source_key") or (str(x.get("release_tag",""))+":"+str(x.get("asset_id",""))+":"+str(x.get("scheduled_at",""))))

def save_queue(obj):
    for attempt in range(5):
        remote=api(f"/repos/{REPO}/contents/{QUEUE}")
        latest=json.loads(base64.b64decode(remote["content"]).decode())
        if not isinstance(latest.get("queue"),list):raise RuntimeError("Remote Threads queue invalid; refusing overwrite.")
        updates={key(x):x for x in obj["queue"]}
        merged=[];seen=set()
        for x in latest["queue"]:
            k=key(x)
            if k in updates:merged.append({**x,**updates[k]});seen.add(k)
            else:merged.append(x)
        merged.extend(v for k,v in updates.items() if k not in seen)
        body={"message":"Update Threads video publishing queue","content":base64.b64encode(json.dumps({"queue":merged},ensure_ascii=False,indent=2).encode()).decode(),"branch":"main","sha":remote["sha"]}
        try:
            api(f"/repos/{REPO}/contents/{QUEUE}","PUT",body)
            local_by_key={key(x):x for x in obj["queue"]}
            final_queue=[]
            for merged_item in merged:
                local=local_by_key.get(key(merged_item))
                if local is not None:
                    local.clear()
                    local.update(merged_item)
                    final_queue.append(local)
                else:
                    final_queue.append(merged_item)
            obj["queue"]=final_queue
            return
        except RuntimeError as e:
            if "HTTP 409" not in str(e) or attempt==4:raise
            time.sleep(attempt+1)

def verify_published_item(item):
    pid=str(item.get("threads_post_id") or "").strip()
    if not pid:return False
    fields="id,permalink,media_type,timestamp,username,text"
    try:
        details=threads_call(pid,"GET",{"fields":fields})
        item["threads_permalink"]=details.get("permalink")
        item["threads_username"]=details.get("username")
        item["threads_media_type"]=details.get("media_type")
        item["threads_timestamp"]=details.get("timestamp")
        item["verification_checked_at"]=datetime.now(timezone.utc).isoformat()
        item.pop("verification_error",None)
        if not item.get("threads_permalink"):
            item["verification_error"]="Threads API returned the post but no permalink."
    except Exception as e:
        item["verification_checked_at"]=datetime.now(timezone.utc).isoformat()
        item["verification_error"]=str(e)[:1200]
    return True

def main():
    obj=load_queue()
    verified_changed=False
    for item in obj["queue"]:
        if item.get("status")=="published" and item.get("threads_post_id") and not item.get("threads_permalink"):
            if verify_published_item(item):verified_changed=True
    if verified_changed:save_queue(obj)
    now=datetime.now(timezone.utc)
    ready=[]
    for x in obj["queue"]:
        if x.get("status")!="pending" or x.get("approved") is not True:continue
        try:
            dt=datetime.fromisoformat(str(x.get("scheduled_at","")).replace("Z","+00:00"))
            if dt.tzinfo is None:raise ValueError("timezone missing")
            if dt.astimezone(timezone.utc)<=now:ready.append(x)
        except Exception as e:
            x["status"]="error";x["error"]="Invalid scheduled_at: "+str(e)[:300];x["processed_at"]=now.isoformat();save_queue(obj)
    if not ready:print("No approved Threads videos are due.");return
    ready.sort(key=lambda x:str(x.get("scheduled_at") or ""))
    due_count=len(ready)
    ready=ready[:1]
    print(f"Due Threads items: {due_count}; this run will publish only the earliest scheduled Short.")
    for item in ready:
        item["status"]="uploading";item["started_at"]=datetime.now(timezone.utc).isoformat();save_queue(obj)
        try:
            result=publish(item);item.update(result);item["status"]="published"
            print("THREADS VIDEO POST: SUCCESS",item.get("asset_name"),"Post ID:",item["threads_post_id"])
        except Exception as e:
            item["status"]="error";item["error"]=str(e)[:2500]
            print("THREADS VIDEO ERROR",item.get("asset_name"),item["error"])
        item["processed_at"]=datetime.now(timezone.utc).isoformat();save_queue(obj)

if __name__=="__main__":
    if not THREADS_TOKEN:raise SystemExit("THREADS_ACCESS_TOKEN secret is missing.")
    main()
