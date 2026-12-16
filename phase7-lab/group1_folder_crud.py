#!/usr/bin/env python3
"""Disposable native Files UI folder lifecycle; never seed or delete via host FS."""
import csv,io,os,re,secrets,string,stat,subprocess,time
from pathlib import Path
from panel_capture import png
from group1_contract import parse_destination

def name_for_test():
    return "idrd"+"".join(secrets.choice(string.ascii_lowercase) for _ in range(6))

def lines_from_tsv(raw,w,h):
    groups={}
    for row in csv.DictReader(io.StringIO(raw),delimiter="\t"):
        if row.get("level")!="5":continue
        try:
            if float(row["conf"])<60 or not row["text"].strip():continue
            x,y,a,b=(int(row[k]) for k in ("left","top","width","height"))
            if not (0<=x<w and 0<=y<h and 0<a<=w-x and 0<b<=h-y):continue
            groups.setdefault(tuple(row[k] for k in ("block_num","par_num","line_num")),[]).append((x,y,a,b,row["text"]))
        except (KeyError,ValueError,TypeError):continue
    result=[]
    for group in groups.values():
        group.sort()
        label=" ".join(v[4] for v in group).casefold().strip()
        left=min(v[0] for v in group);right=max(v[0]+v[2] for v in group)
        top=min(v[1] for v in group);bottom=max(v[1]+v[3] for v in group)
        result.append((label,(left+right)/(2*w),(top+bottom)/(2*h)))
    return result

def unique(lines,label,lo=0,hi=1):
    hits=[(x,y) for text,x,y in lines if text==label.casefold() and lo<y<hi]
    return hits[0] if len(hits)==1 else None

def empty_local(raw,w,h):
    result=parse_destination(raw,w,h)
    return result["passed"] and any(label in ("on my iphone is empty","no items","no files") for label,_ in result["lines"])

def matching_dirs(root,name):
    """Only name/type/inode of our unique fixture, no contents or writes."""
    if not re.fullmatch(r"idrd[a-z]{6}",name):raise ValueError("invalid fixture name")
    root=root.resolve(strict=True)
    start=(root/"private/var/mobile").resolve(strict=True)
    if not start.is_relative_to(root):raise ValueError("unexpected mobile root")
    matches=[];seen=0
    def failed(error):raise error
    for parent,dirs,_ in os.walk(start,followlinks=False,onerror=failed):
        seen+=1
        if seen>200000:raise ValueError("fixture scan budget exceeded")
        for d in list(dirs):
            path=Path(parent)/d
            if path.is_symlink():dirs.remove(d);continue
            if d.casefold()==name:
                s=path.lstat()
                if not stat.S_ISDIR(s.st_mode):raise ValueError("unexpected fixture type")
                matches.append({"path":str(path.relative_to(root)),"dev":s.st_dev,"ino":s.st_ino})
    return sorted(matches,key=lambda item:item["path"])

class FolderJourney:
    """One user-equivalent touch per observed screen, with a bounded deadline."""
    def __init__(self,root,directory,pid,baseline,raw,save,tap,key,long_press,keyboard):
        self.root=root;self.d=directory;self.pid=pid;self.save=save;self.tap=tap
        self.key=key;self.long_press=long_press;self.keyboard=keyboard
        self.name=name_for_test();self.phase="menu";self.start=time.monotonic()
        self.last_action=baseline[2];self.last_read=-1e9;self.reads=0
        self.created=None;self.done=False;self.failed=False;self.events=[]
        if not empty_local(raw,*baseline[:2]) or matching_dirs(root,self.name):
            raise ValueError("empty local folder and unique synthetic name required")
        self.save(self.d,"crud-baseline",baseline,pid=pid,fixture=self.name,filesystem=[])
    def begin(self,sock,frame):
        # Original native terminal screenshot 16912216294 has the ellipsis
        # at this normalized position. The caller has verified its title/list.
        self.tap(sock,self.d,"crud-menu-tap",frame,(.90,.082),pid=self.pid,fixture=self.name)
    def advance(self,phase,frame):
        self.phase=phase;self.last_action=frame[2];self.last_read=-1e9
        self.start=time.monotonic();self.reads=0
    def fail(self,frame,reason):
        self.save(self.d,"crud-failed",frame,pid=self.pid,fixture=self.name,phase=self.phase,reason=reason)
        self.failed=True
    def update(self,sock,frame,pid):
        if self.done or self.failed:return
        now=time.monotonic()
        if now-self.start>40:return self.fail(frame,"phase-timeout")
        if pid is None:return
        if pid!=self.pid:return self.fail(frame,"target-pid-changed")
        if frame[2]<=self.last_action or now-self.start<2 or now-self.last_read<5:return
        if self.reads>=5:return self.fail(frame,"recognition-budget")
        self.last_read=now;self.reads+=1
        w,h,_,pixels,_=frame
        raw=subprocess.run(["tesseract","stdin","stdout","-l","eng","--psm","11","tsv"],
            input=png(w,h,pixels),stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=12).stdout.decode(errors="replace")
        labels=lines_from_tsv(raw,w,h)
        def evidence(name,**extra):
            self.save(self.d,"crud-"+name,frame,pid=pid,fixture=self.name,**extra)
            (self.d/("crud-"+name+".tsv")).write_text(raw)
        def action(name,point):
            evidence(name,point=point)
            self.tap(sock,self.d,"crud-"+name+"-tap",frame,point,pid=pid,fixture=self.name)
        if self.phase=="menu":
            point=unique(labels,"new folder",.07,.75)
            if point:
                action("new-folder",point);self.advance("name",frame)
        elif self.phase=="name":
            # Never type into an unknown screen. The default name plus a
            # confirmed native keyboard is evidence of the naming editor.
            default=unique(labels,"untitled folder",.08,.72)
            if default and self.keyboard(frame):
                evidence("name-editor")
                for c in self.name:self.key(sock,ord(c)-ord("a")+4)
                self.advance("commit",frame)
        elif self.phase=="commit":
            field=unique(labels,self.name,.08,.72)
            done=unique(labels,"done",.025,.22) or unique(labels,"create",.025,.30)
            if field and self.keyboard(frame) and done:
                action("commit",done);self.advance("created",frame)
            elif field and self.keyboard(frame):
                evidence("commit",method="native-return")
                self.key(sock,0x28);self.advance("created",frame)
        elif self.phase=="created":
            point=unique(labels,self.name,.18,.88)
            title=unique(labels,"on my iphone",.04,.24)
            if point and title and not self.keyboard(frame):
                found=matching_dirs(self.root,self.name)
                if len(found)==1:
                    self.created=found[0]
                    evidence("created",filesystem=found,point=point)
                    self.long_press(sock,frame,point)
                    self.advance("delete-menu",frame)
        elif self.phase=="delete-menu":
            point=unique(labels,"delete",.08,.94)
            # A context menu must visibly refer to our selected fixture.
            if point and unique(labels,self.name,.04,.90):
                action("delete",point);self.advance("deleted",frame)
        elif self.phase=="deleted":
            if empty_local(raw,w,h):
                path=self.root/self.created["path"]
                if not os.path.lexists(path):
                    evidence("deleted",filesystem_original_absent=True,created=self.created)
                    self.done=True
            else:
                point=unique(labels,"delete",.15,.88)
                if point and any(self.name in label for label,_,_ in labels):
                    action("confirm-delete",point);self.advance("final",frame)
        elif self.phase=="final":
            if empty_local(raw,w,h) and not os.path.lexists(self.root/self.created["path"]):
                evidence("deleted",filesystem_original_absent=True,created=self.created)
                self.done=True
