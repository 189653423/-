#!/usr/bin/env python3
"""Group 1 native touchscreen/keyboard and original app UI evidence.

No credentials or submission. Known stock-screen patches from actual artifacts.
Known Browse and synthetic typing use actual frame replay references.
One bounded recognition call is reserved for the previously unseen destination.
"""
import base64,csv,errno,hashlib,io,json,os,select,socket,stat,struct,subprocess,sys,time
from pathlib import Path
from panel_capture import record,png
from panel_ui import atomic,home_scores,matches_home,SIZE,OFFSETS,TOUCH
from panel_services import settings_scores,matches_settings,save_json
from panel_service_keyboard import sheet_scores,matches_sheet,form_scores,matches_form,fresh_live,stable_pid

from group1_observations import browse_location,browse_selected,typed_text,StableObservation,files_loading,_neutral_caret
from group1_contract import destination_header,parse_destination,delete_observation
from group1_folder_crud import FolderJourney

KEY=0x594b4449
# Actual original scanouts: QuickPath 16725804735, Contacts 16719219456,
# Files error 16720717506, Files Recents 16722676750.
TUTORIAL=(
 (.5,.87,"////////////////////////////////////////////////////JiYmZGRk////////////AAAAWlpaAAAA////////AAAA////////////////////////////////////////////////"),
 (.5,.943,"/v7+/v7+/v7+/v7+/v7+/v7+/Pz8/Pz8/Pz8/Pz8/Pz8/Pz8AIj/AIj/AIj/+/v73+37AIj/AIj/+vr6r9j8+vr63+37+vr6+Pj4+Pj4+Pj4+Pj4+Pj4+Pj49fX19fX19fX19fX19fX19fX1"),
)
CONTACTS=(
 (.5,.082,"////////////////////////////////////////////////zMzM////AAAA////ZGRk////BgYGAAAAAAAAXl5e////////////////////////////////////////////////////////"),
 (.5,.45,"ioqOioqOioqOioqOioqOioqOioqO////////////jY2RioqOioqO////////////////ioqOioqOioqOwMDCk5OWioqOioqOioqO////////////////ioqO////////////////////4+Pk"),
 (.5,.518,"////////////////////////////////////////////////AAAAAAAA////AAAAAAAAPT09AAAA////////AAAAmZmZ////////////////////////////////////////////////////"),
 (.5,.592,"////////////////////////////////////////////////AIj/////////////////////AIj/AIj/AIj/F5P/G5X/////////////////////////////////////////////////////"),
)
FILES_ERROR=(
 (.5,.526,"////////////////////////////////////////////////AAAA////AAAAAAAAAAAA////AAAA////AAAAAAAA/////f39////////////////////////////////////////////////"),
 (.5,.55,"AAAA////LS0tAAAA/////f39////////////////////////////////////////////////////ioqOioqOjIyQ6Ojp////////////////1dXW////ioqO////////////////////////"),
 (.5,.626,"////////////////////////////////////////////////////////////////AIj/9Pn/////////////YbX/mM//9Pn/////////////////////////////////////////////////"),
)
RECENTS=(
 (.18,.149,"////////////////////////////////////////////////////AAAAQkJCAAAA////AAAAAAAA////////////AAAAOzs7////AAAAAAAA////////AAAA////////////////////////"),
 (.115,.145,"////////////////////////////////////////////////AAAA////////AAAA////////AAAA////AAAA////AAAA////AAAA////AAAA////AAAA////////////////////////////"),
 (.27,.148,"////////////////////////////////////////////////////AAAAAAAAAAAAHx8fAAAAIiIiAAAA////////AAAA////////AAAA////////AAAA////////////////////////////"),
)
# Actual translucent native keyboard, run 49261470978 artifact 16741355196.
# Samples cover the glyphs a/d/g, q/p, v and backspace, not opaque keycaps.
GLYPHS=(
 (.107,.761,"/////////////////////////v7+AAAAAAAAAAAAAAAAt7e3////////////////////AAAAPj4+AAAAAAAAAAAAAAAAAAAAAAAA////////////////AAAADg4OAAAAAAAAAAAAR0dHAAAA"),
 (.304,.761,"////////////////iYmJAAAAAAAAAAAAAAAAAAAAiYmJAAAA////////////////AAAAAAAA////////////////n5+fAAAA9PT0////////////AAAAAAAAAAAAAAAAAAAAAAAAxcXFAAAA"),
 (.499,.761,"////////////////////////TU1NAAAAAAAAAAAAAAAAAAAAAAAA////////////////AAAAAAAA////////////////AAAAAAAA////////////////AAAA////AAAAAAAAAAAAbW1tAAAA"),
 (.94,.699,"AAAA////AAAAAAAAAAAA////AAAAICAg////////////AAAAAAAA////////////////AAAAAAAA////////////////AAAAAAAAAAAA////////k5OTAAAAAAAA////////////////////"),
 (.054,.699,"////////AAAAAAAAAAAAw8PD////AAAA////////////////8PDwAAAA////////////////////AAAA////////////////////AAAAAAAA////////AAAA////////////////////////"),
 (.501,.826,"////////////////////////AAAA////////////QkJCAAAAAAAAtLS0////////AAAA////////AAAA////AAAADQ0N////////AAAAz8/PAAAA////////////////AAAA////////////"),
 (.928,.826,"IiIiAAAAAAAAAAAAAAAAAAAA////////////////////////////////AAAAxcXFtbW1AAAA////////////AAAAAAAA////////JSUlAwMD////////MzMzXl5e////////////////////"),
)
# Original Files error page, artifact 16740314204, enabled back chevron.
ERROR_BACK=(.094,.082,"/v7+/v7+/v7+/v7+/v7+EBAQ/v7+/v7+yMjIEBAQJSUl/v7+EBAQEBAQ/v7+/v7+/v7+/v7+LCwsEBAQ/v7+/v7+/v7+/v7+/v7+/v7+ZWVlEBAQb29v/v7+/v7+/v7+/v7+/v7+/v7+EBAQ")
TARGETS=("account-keyboard","contacts","files","provider")
def score(frame,patch,dx=.012,dy=.0075):
    w,h,_,pixels,_=frame
    if (w,h)!=SIZE or len(pixels)!=w*h*4:return 999.0
    x,y,b64=patch;expected=base64.b64decode(b64,validate=True)
    if len(expected)!=108:raise ValueError("invalid template length")
    sample=bytearray()
    for oy in OFFSETS:
        for ox in OFFSETS:
            p=4*(round((y+oy*dy)*h)*w+round((x+ox*dx)*w))
            sample.extend(pixels[p:p+3])
    return sum(abs(a-b) for a,b in zip(sample,expected))/108
def scores(frame,patches):return [score(frame,p) for p in patches]
def match(frame,patches,threshold=12):return max(scores(frame,patches))<=threshold

def glyph_scores(frame):
    return [score(frame,p,.004,.003) for p in GLYPHS]
def observed_keyboard(frame):
    # The actual transparent layout has no continuous opaque keycap rows.
    # Require the known glyph pattern or an unambiguous original keycap grid.
    s=glyph_scores(frame)
    if max(s)<=18:return (.107,.761)
    return keyboard_grid(frame)

def key_packet(usage,down):
    if not isinstance(usage,int) or not 4<=usage<=0x2a or down not in (0,1):raise ValueError("invalid key")
    return struct.pack("<5I",KEY,7,usage,down,0)
def key(sock,usage):
    sock.sendall(key_packet(usage,1));time.sleep(.08);sock.sendall(key_packet(usage,0));time.sleep(.15)
class Control:
    """One native request, only on the already isolated loopback namespace."""
    def __init__(self,port=27049):
        self.listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        self.listener.bind(("127.0.0.1",port))
        self.listener.listen(2)
        self.listener.setblocking(False)
        self.peer=None
        self.pending=b""
        self.sent=False
    def pump(self):
        if self.sent:return
        if self.peer is None:
            try:self.peer,addr=self.listener.accept()
            except BlockingIOError:return
            if addr[0]!="127.0.0.1":
                self.peer.close();self.peer=None;return
            self.peer.setblocking(False)
            self.pending=b""
        try:part=self.peer.recv(64)
        except BlockingIOError:return
        if not part:
            self.peer.close();self.peer=None;self.pending=b"";return
        self.pending+=part
        expected=b"IDROID-GROUP1\n"
        if not expected.startswith(self.pending):
            self.peer.close();self.peer=None;self.pending=b""
    def send(self):
        if self.sent or self.peer is None or self.pending!=b"IDROID-GROUP1\n":return False
        self.peer.settimeout(2)
        try:self.peer.sendall(b"GO\n")
        except OSError:
            self.peer.close();self.peer=None;self.pending=b"";return False
        self.peer.close();self.peer=None;self.sent=True
        return True
    def close(self):
        if self.peer is not None:self.peer.close()
        self.listener.close()

def field_pixels(frame):
    # Same field in actual original 1170x2532 manual form; omit leading
    # caret area. Positive insertion must change placeholder pixels broadly.
    w,h,_,p,_=frame
    return bytes(p[4*(y*w+x)+k] for y in range(round(.485*h),round(.522*h),3)
                 for x in range(round(.15*w),round(.76*w),3) for k in range(3))
def deletion_pixels(frame):
    # The moving blue insertion caret is not a deleted character.
    return _neutral_caret(field_pixels(frame))
def difference(a,b):
    if not a or len(a)!=len(b):return 999.0
    return sum(abs(x-y) for x,y in zip(a,b))/len(a)

def bright_runs(frame,y):
    # White keycap backgrounds with contrasting separators in a fresh light
    # English keyboard. Infer key centers from observed pixels, not blind taps.
    w,h,_,p,_=frame;step=4;out=[];start=None
    for x in range(round(.015*w),round(.985*w),step):
        i=4*(y*w+x);rgb=p[i:i+3];white=min(rgb)>=240 and max(rgb)-min(rgb)<=13
        if white and start is None:start=x
        if not white and start is not None:
            if .055*w<=x-start<=.115*w:out.append((start+x)/2)
            start=None
    if start is not None:
        x=round(.985*w)
        if .055*w<=x-start<=.115*w:out.append((start+x)/2)
    return out
def keyboard_grid(frame):
    w,h,_,_,_=frame
    if (w,h)!=SIZE:return None
    rows={9:[],10:[]}
    for y in range(round(.64*h),round(.95*h),8):
        r=bright_runs(frame,y)
        if len(r) not in rows:continue
        gaps=[(b-a)/w for a,b in zip(r,r[1:])]
        if all(.075<=g<=.115 for g in gaps):
            rows[len(r)].append((y,r))
    bands=[]
    for n,lines in rows.items():
        current=[]
        for item in lines:
            if current and item[0]-current[-1][0]>16:
                if len(current)>=3:bands.append((n,current[len(current)//2]))
                current=[]
            current.append(item)
        if len(current)>=3:bands.append((n,current[len(current)//2]))
    candidates=[]
    for n,(y,top) in bands:
        if n!=10:continue
        for m,(z,mid) in bands:
            if m!=9 or not .025*h<=z-y<=.085*h:continue
            if all(abs(mid[i]-(top[i]+top[i+1])/2)<.024*w for i in range(9)):
                candidates.append((mid[0]/w,z/h))
    return candidates[0] if len(candidates)==1 else None

def footer_columns(frame):
    # Do not mistake the historical single incomplete Recents blob for
    # three rendered tab controls. Require separated dark marks in all thirds.
    w,h,_,p,_=frame
    counts=[]
    for lo,hi in ((.09,.36),(.38,.62),(.64,.91)):
        n=0
        for y in range(round(.90*h),round(.975*h),5):
            for x in range(round(lo*w),round(hi*w),5):
                rgb=p[4*(y*w+x):4*(y*w+x)+3]
                if max(rgb)<155:n+=1
        counts.append(n)
    return counts

def verify_destination_once(frame,directory):
    # No reference exists for this previously unseen destination, and the
    # unprivileged panel has no cross-app accessibility API. One local OCR
    # invocation only, after a stable, non-error navigation title.
    w,h,_,pixels,_=frame
    raw=subprocess.run(["tesseract","stdin","stdout","-l","eng","--psm","11","tsv"],
        input=png(w,h,pixels),stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=15).stdout.decode(errors="replace")
    atomic(directory/"local-destination.tsv",raw.encode())
    return parse_destination(raw,w,h)

def save(directory,name,frame,**extra):
    w,h,seq,p,digest=frame
    atomic(directory/(name+".png"),png(w,h,p))
    save_json(directory/(name+".json"),dict(sequence=seq,frame_sha256=digest,width=w,height=h,**extra))
def tap(sock,directory,name,frame,xy,**extra):
    x,y=xy
    if not (0<x<1 and 0<y<1):raise ValueError("invalid touch")
    save(directory,name,frame,x=x,y=y,**extra)
    sock.sendall(struct.pack("<IIIff",TOUCH,0,0,x,y));time.sleep(.12)
    sock.sendall(struct.pack("<IIIff",TOUCH,0,2,x,y))

def local_launch_ready(root,target):
    """Wait for independent synthetic background probes to finish before UI.
    This is scheduling only; each probe still has its own acceptance gate.
    Never bypass real launchd, watchdog, or original application policies.
    """
    if target not in ("files","contacts"):
        return True
    logdir=root/"private/var/tmp"
    required={
        "phase7-account-startup.log":"startup-probe-finished",
        "phase7-socket-activation.log":"activation=pass",
        "phase7-local-"+target+".log":"local-finished=1",
        "phase7-fileport-capability.log":"fileport-capability-finished=1",
    }
    # The independent fileport failure must not prevent diagnosing the UI.
    # It remains a failure of the final combined acceptance.
    try:
        for name,marker in required.items():
            lines=(logdir/name).read_text(errors="replace").splitlines()
            if marker not in lines and not (name=="phase7-fileport-capability.log" and
                any(line.startswith("fileport-capability-failed=") for line in lines)):
                return False
    except OSError:
        return False
    return True

class Journey:
    def __init__(self,directory,root,target,control=None,crud=False):
        self.d=directory;self.target=target;self.ready=root/"private/var/idroid/home-ready"
        self.control=control
        self.crud=crud
        self.folder=None
        self.root=root
        self.prereqs_ready=False
        self.home_idle=None
        self.dead_since=None
        self.phase="home";self.since=time.monotonic();self.pid=None;self.attempts=0
        self.observed=False;self.baseline=None;self.before=None;self.last=None;self.confirm=0
        self.error_retried=False;self.error_back=False;self.ocr_used=False;self.done=False
        self.route_stable=StableObservation()
        self.loading_stable=StableObservation()
        self.selection_stable=StableObservation()
        self.source_header=None
        self.delete_index=0;self.delete_sequence=None;self.delete_mode=None
        self.delete_modes=[];self.delete_before=None
    def advance(self,phase):
        self.phase=phase;self.since=time.monotonic();self.confirm=0
        print("group1-phase",phase,flush=True)
    def finish(self,frame,**extra):
        save(self.d,"terminal",frame,target=self.target,pid=self.pid,**extra)
        self.done=True;self.advance("done")
    def issue_delete(self,sock,frame,mode):
        # Both routes use original native input; never tap Account Continue.
        # The backspace glyph is confirmed on the real visible keyboard.
        s=glyph_scores(frame)
        if max(s)>18:return False
        name="delete-"+str(self.delete_index+1)+"-"+mode
        if mode=="hid":
            save(self.d,name,frame,pid=self.pid,glyph_scores=s)
            key(sock,0x2a)
        else:
            tap(sock,self.d,name,frame,(.928,.826),pid=self.pid,glyph_scores=s)
        self.delete_sequence=frame[2];self.delete_before=deletion_pixels(frame)
        self.delete_mode=mode;self.since=time.monotonic()
        return True

    def long_press(self,sock,frame,xy):
        x,y=xy
        if not (0<x<1 and 0<y<1):raise ValueError("invalid long press")
        save(self.d,"crud-folder-long-press",frame,pid=self.pid,x=x,y=y,fixture=self.folder.name)
        sock.sendall(struct.pack("<IIIff",TOUCH,0,0,x,y));time.sleep(.9)
        sock.sendall(struct.pack("<IIIff",TOUCH,0,2,x,y))

    def update(self,sock,frame):
        w,h,_,p,digest=frame
        if (w,h)!=SIZE or self.done:return
        now=time.monotonic();elapsed=now-self.since
        home=home_scores(w,h,p);on_home=matches_home(home)
        live=fresh_live(self.d);pid=stable_pid(self.d)
        if live and live.get("pid"):self.observed=True
        if self.folder is not None:
            try:
                self.folder.update(sock,frame,pid if not on_home else None)
                if self.folder.done:
                    self.finish(frame,local_location_candidate=True,local_labels=self.crud_labels,folder_crud=True,fixture=self.folder.name)
                elif self.folder.failed:self.advance("folder-crud-failed")
            except (OSError,ValueError,subprocess.SubprocessError) as e:
                self.folder.fail(frame,type(e).__name__);self.advance("folder-crud-failed")
            return
        if self.target=="provider":
            if self.phase=="home" and self.ready.is_file() and pid and self.control is not None and self.control.send():
                self.pid=pid;save(self.d,"provider-trigger",frame,pid=pid);self.advance("provider-running")
            return
        if self.phase=="home":
            if not (self.ready.is_file() and on_home and live is not None and not live.get("pid")):
                self.since=now;return
            if self.target in ("files","contacts") and not self.prereqs_ready:
                self.prereqs_ready=local_launch_ready(self.root,self.target)
                self.since=now
                if self.prereqs_ready:
                    print("group1-local-launch-prerequisites-finished",flush=True)
                return
            # A settled original Home and no live target, after background
            # probes finish, are prerequisites for an ordinary app launch.
            if elapsed<(60 if self.target=="account-keyboard" else 30):return
            if self.target=="account-keyboard":
                self.attempts=1;tap(sock,self.d,"settings-tap-1",frame,(.619,.695),scores=home)
                self.advance("settings-root")
            elif self.control is not None and self.control.send():
                save(self.d,"launch-trigger",frame,home_scores=home);self.advance("app-root")
            return
        if self.target=="account-keyboard":
            root=settings_scores(w,h,p)
            if self.phase=="settings-root":
                if pid and matches_settings(root):
                    self.pid=pid;tap(sock,self.d,"account-tap",frame,(.50,.245),scores=root,pid=pid)
                    self.advance("account-sheet")
                elif live is not None and not live.get("pid") and on_home:
                    # A crashed or late launch can be retried only on a fresh
                    # stable home layout with no active native Settings PID.
                    if self.dead_since is None:self.dead_since=now
                    if self.attempts<3 and elapsed>=75 and now-self.dead_since>=25:
                        self.attempts+=1
                        tap(sock,self.d,"settings-tap-"+str(self.attempts),frame,(.619,.695),scores=home)
                        self.since=now;self.dead_since=None
                else:self.dead_since=None
                return
            if not pid or pid!=self.pid or elapsed<3:return
            if self.phase=="account-sheet":
                s=sheet_scores(w,h,p)
                if matches_sheet(s):tap(sock,self.d,"manual-tap",frame,(.50,.79),scores=s,pid=pid);self.advance("manual-form")
            elif self.phase=="manual-form":
                s=form_scores(w,h,p)
                if matches_form(s):tap(sock,self.d,"focus-tap",frame,(.50,.502),scores=s,pid=pid);self.advance("tutorial")
            elif self.phase=="tutorial":
                if matches_form(form_scores(w,h,p)) and match(frame,TUTORIAL):
                    tap(sock,self.d,"tutorial-continue",frame,(.50,.943),scores=scores(frame,TUTORIAL),pid=pid);self.advance("keyboard")
                elif elapsed>=12 and observed_keyboard(frame):self.advance("keyboard")
            elif self.phase=="keyboard":
                point=observed_keyboard(frame)
                if point and matches_form(form_scores(w,h,p)) and typed_text(frame)=="" and not match(frame,TUTORIAL):
                    self.baseline=field_pixels(frame);save(self.d,"empty-keyboard",frame,pid=pid)
                    tap(sock,self.d,"software-a",frame,point,glyph_scores=glyph_scores(frame),pid=pid)
                    self.advance("typed-a")
            elif self.phase=="typed-a":
                diff=difference(self.baseline,field_pixels(frame))
                if diff>=1.2 and typed_text(frame)=="a":
                    save(self.d,"typed-a",frame,pid=pid,field_difference=diff,text="a")
                    key(sock,5);key(sock,6);self.before=field_pixels(frame);self.advance("typed-abc")
            elif self.phase=="typed-abc":
                diff=difference(self.before,field_pixels(frame))
                if diff>=.3 and difference(self.baseline,field_pixels(frame))>=1.2 and typed_text(frame)=="abc":
                    save(self.d,"typed-abc",frame,pid=pid,field_difference=diff,text="abc")
                    self.advance("delete-characters")
            elif self.phase=="delete-characters":
                if self.delete_sequence is None:
                    if not self.issue_delete(sock,frame,"hid") and elapsed>=25:
                        save(self.d,"delete-timeout",frame,pid=pid,step=self.delete_index+1,mode="no-confirmed-keyboard")
                        self.advance("delete-timeout")
                    return
                change=difference(self.delete_before,deletion_pixels(frame))
                if max(glyph_scores(frame))<=18 and delete_observation(self.delete_index,frame[2],self.delete_sequence,typed_text(frame),change):
                    save(self.d,"delete-result-"+str(self.delete_index+1),frame,pid=pid,mode=self.delete_mode,field_difference=change,text=typed_text(frame))
                    self.delete_modes.append(self.delete_mode)
                    self.delete_index+=1
                    self.delete_sequence=None
                    self.since=now
                    if self.delete_index==3:self.advance("cleared")
                elif 12<=elapsed<25 and change<=.15 and self.delete_mode=="hid":
                    # One guarded native screen-key fallback on an unchanged
                    # field. Record it separately; it cannot pass the HID gate.
                    self.issue_delete(sock,frame,"touch")
                elif elapsed>=25:
                    save(self.d,"delete-timeout",frame,pid=pid,step=self.delete_index+1,mode=self.delete_mode)
                    self.advance("delete-timeout")
            elif self.phase=="cleared":
                diff=difference(self.baseline,field_pixels(frame))
                if diff<=.45 and typed_text(frame)=="":
                    self.confirm+=1
                    if self.confirm>=2:self.finish(frame,field_restored=diff,typed_and_cleared_candidate=True,delete_modes=self.delete_modes)
                else:self.confirm=0
            return
        if not pid or on_home:
            self.route_stable.update(now,None,False,3)
            self.loading_stable.update(now,None,False,120)
            self.selection_stable.update(now,None,False,120)
            return
        if self.pid is None:self.pid=pid
        if pid!=self.pid or elapsed<5:
            self.loading_stable.update(now,None,False,120)
            self.selection_stable.update(now,None,False,120)
            return
        if self.target=="contacts":
            if match(frame,CONTACTS):
                self.confirm+=1
                if self.confirm>=2:self.finish(frame,contacts_scores=scores(frame,CONTACTS))
            else:self.confirm=0
            return
        # Observe the real late Browse screen before interpreting transient
        # error/modal frames. Never spend the single OCR attempt here.
        if self.phase in ("app-root","browse"):
            loc=browse_location(frame)
            if self.route_stable.update(now,(pid,"browse"),loc is not None,3):
                point,ss=loc
                tap(sock,self.d,"local-location-tap",frame,point,label="On My iPhone",browse_scores=ss,pid=pid)
                self.before=digest;self.source_header=destination_header(frame);self.advance("local-location")
                return
        if match(frame,FILES_ERROR):
            if self.phase=="local-location":
                self.route_stable.update(now,None,False,10)
                self.loading_stable.update(now,None,False,120)
                self.selection_stable.update(now,None,False,120)
            if self.phase=="app-root" and not self.error_retried:
                self.error_retried=True
                tap(sock,self.d,"files-retry",frame,(.50,.626),scores=scores(frame,FILES_ERROR))
                self.since=now
            elif self.phase=="app-root" and self.error_retried and not self.error_back and elapsed>=25 and score(frame,ERROR_BACK,.004,.004)<=12:
                # The actual original Files error view has a back chevron.
                # Try ordinary navigation to its parent once, not repeated reloads.
                self.error_back=True
                tap(sock,self.d,"files-error-back",frame,ERROR_BACK[:2],pid=pid,error_scores=scores(frame,FILES_ERROR),back_score=score(frame,ERROR_BACK,.004,.004))
                self.before=digest;self.advance("browse")
            return
        if self.phase=="app-root":
            footer=footer_columns(frame)
            if match(frame,RECENTS) and min(footer)>=16:
                # A three-control footer on the known Recents screen; the
                # rightmost ordinary tab is Browse. No destructive operation.
                save(self.d,"files-recents",frame,pid=pid,footer_dark_counts=footer)
                tap(sock,self.d,"browse-tap",frame,(.78,.942),recents_scores=scores(frame,RECENTS),footer_dark_counts=footer)
                self.before=digest;self.advance("browse")
        elif self.phase=="local-location":
            # A fully rendered navigation title is not a loaded directory.
            # Actual artifact 16752865120 showed the static LOADING label
            # while the old test consumed its one destination recognition.
            loading=files_loading(frame)
            if self.loading_stable.update(now,(pid,"loading"),loading,120):
                save(self.d,"local-loading-timeout",frame,pid=pid,reason="persistent-loading",observed_seconds=120)
                self.advance("local-loading-timeout")
                return
            if loading:
                self.route_stable.update(now,None,False,10)
                self.selection_stable.update(now,None,False,120)
                return
            hdr=destination_header(frame)
            # A selected row is still Browse, not a loaded destination.
            # Do not consume the recognition attempt on the unchanged title.
            still_browse=(browse_selected(frame) or browse_location(frame) is not None or
                          (self.source_header is not None and hdr==self.source_header))
            if self.selection_stable.update(now,(pid,"browse"),still_browse,120):
                save(self.d,"local-selection-timeout",frame,pid=pid,reason="browse-not-transitioned",observed_seconds=120)
                self.advance("local-selection-timeout")
                return
            valid=bool(hdr) and digest!=self.before and not still_browse and not match(frame,RECENTS) and elapsed>=30
            if self.route_stable.update(now,(pid,hdr),valid,10) and not self.ocr_used:
                self.ocr_used=True
                save(self.d,"local-destination",frame,pid=pid)
                result=verify_destination_once(frame,self.d)
                save_json(self.d/"local-destination-labels.json",result)
                if result["passed"]:
                    if self.crud:
                        try:
                            self.crud_labels=result
                            self.folder=FolderJourney(self.root,self.d,pid,frame,(self.d/"local-destination.tsv").read_text(),
                                save,tap,key,self.long_press,observed_keyboard)
                            self.folder.begin(sock,frame);self.advance("folder-crud")
                        except (OSError,ValueError,subprocess.SubprocessError) as e:
                            save(self.d,"crud-failed",frame,pid=pid,reason=type(e).__name__)
                            self.advance("folder-crud-failed")
                    else:self.finish(frame,local_location_candidate=True,local_labels=result)
                else:
                    # Explicitly retain the true failed destination. No blind
                    # tap, no changed-frame-only pass, no repeat OCR.
                    self.advance("local-destination-unverified")

def capture(directory,root,target,seconds=850,crud=False):
    directory.mkdir(parents=True,exist_ok=True)
    control=Control() if target!="account-keyboard" else None
    j=Journey(directory,root,target,control,crud);deadline=time.monotonic()+seconds
    last_saved=-1e9;last_digest=None;count=0
    while time.monotonic()<deadline:
        try:
            with socket.create_connection(("127.0.0.1",27042),timeout=1) as sock:
                sock.settimeout(30);current=None
                while time.monotonic()<deadline:
                    if select.select([sock],[],[],1)[0]:
                        item=record(sock)
                        if item:
                            w,h,seq,pixels=item;current=(w,h,seq,pixels,hashlib.sha256(pixels).hexdigest());count+=1
                    if control:control.pump()
                    if current is None:continue
                    now=time.monotonic()
                    if current[-1]!=last_digest and now-last_saved>=2:
                        save(directory,"latest",current,phase=j.phase,frames=count)
                        last_saved=now;last_digest=current[-1]
                    j.update(sock,current)
        except (OSError,EOFError) as e:
            print("panel-connection",type(e).__name__,str(e),flush=True);time.sleep(1)
    if control:control.close()
    return 0 if j.done or j.phase=="provider-running" else 1

if __name__=="__main__":
    if len(sys.argv) not in (4,5) or sys.argv[3] not in TARGETS:sys.exit(2)
    crud=len(sys.argv)==5 and sys.argv[4]=="--folder-crud"
    if len(sys.argv)==5 and (not crud or sys.argv[3]!="files"):sys.exit(2)
    sys.exit(capture(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3],seconds=1070 if crud else 850,crud=crud))
