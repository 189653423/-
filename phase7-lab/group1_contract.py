"""Pure acceptance contracts; no guest I/O, OCR or provider identity changes."""
import csv
import hashlib
import io
import re

def destination_header(frame):
    # Detect a real upper navigation title, not a centered error or white
    # transition. Ignore the status bar clock when measuring stability.
    w,h,_,p,_=frame
    if (w,h)!=(1170,2532) or len(p)!=4*w*h:return None
    y0,y1=round(.085*h),round(.23*h)
    x0,x1=round(.03*w),round(.90*w)
    dark=0;rows=0
    digest=hashlib.sha256()
    for y in range(y0,y1,4):
        row=p[4*(y*w+x0):4*(y*w+x1):4]
        n=sum(v<90 for v in row)
        dark+=n
        rows+=n>=10
        digest.update(row)
    return digest.hexdigest() if rows>=8 and dark>=120 else None

def parse_destination(raw,w,h):
    groups={}
    for row in csv.DictReader(io.StringIO(raw),delimiter="\t"):
        if row.get("level")!="5" or not row.get("text","").strip():continue
        try:
            if float(row["conf"])<60:continue
            k=tuple(row[x] for x in ("block_num","par_num","line_num"))
            left,top,width,height=(int(row[x]) for x in ("left","top","width","height"))
            if not (0<=left<w and 0<=top<h and 0<width<=w-left and 0<height<=h-top):continue
            groups.setdefault(k,[]).append((row["text"],left,top,height))
        except (ValueError,KeyError,TypeError):continue
    lines=[]
    for words in groups.values():
        words.sort(key=lambda t:t[1])
        label=" ".join(x[0] for x in words).casefold()
        y=(min(x[2] for x in words)+max(x[2]+x[3] for x in words))/2/h
        lines.append((label,y))
    title=any(label=="on my iphone" and .04<y<.24 for label,y in lines)
    errors=any(any(x in label for x in ("content unavailable","try again","unknown error","could not be displayed","loading")) for label,_ in lines)
    listing=any(label in ("no items","no files","fitness","on my iphone is empty") and .20<y<.90 for label,y in lines)
    return {"title":title,"listing":listing,"error":errors,"passed":title and listing and not errors,"lines":[[x,round(y,4)] for x,y in lines]}

def provider_negative(native):
    # An unregistered standalone CLI is not a registered provider. A real
    # documented provider-not-found result tests rejection, not domain access.
    lines=native.splitlines()
    return (lines.count("group1-provider-callback=1 domain=NSFileProviderErrorDomain code=-2001 count=-1")==1
            and lines.count("group1-provider-unregistered-caller=1")==1
            and lines.count("group1-provider-finished=0")==1
            and lines.count("group1-provider-finished=1")==0
            and sum(x.startswith("group1-provider-callback=") for x in lines)==1
            and not any(x.startswith("group1-failed=") for x in lines))

def delete_observation(index,sequence,issued_sequence,typed,change):
    """Observe a fresh character-deletion result; never send a batch blindly.

    The intermediate 'ab' lacks a reference scanout, so its changed field
    remains a candidate for visual review. The next 'a' and final empty
    field must match independent native text references.
    """
    if sequence<=issued_sequence or not 0<=index<=2 or change<.3:
        return False
    return typed is None if index==0 else typed==("a" if index==1 else "")

def target_watchdogs(boot,target):
    """Recognize original launch AND scene watchdogs by exact bundle identity."""
    bundle={"account-keyboard":"com.apple.Preferences",
            "files":"com.apple.DocumentsApp",
            "contacts":"com.apple.MobileAddressBook"}.get(target)
    if not bundle:
        return []
    token="app<"+bundle+"("
    return [line for line in boot.splitlines() if
            "watchdog transgression:" in line and token in line]
