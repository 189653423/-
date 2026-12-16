#!/usr/bin/env python3
"""Fail-closed evidence checks for group 1; semantic review remains explicit."""
import hashlib,json,os,re,struct,sys,zlib
from pathlib import Path
from check_local_services import check as check_local
from group1_panel import (SIZE,CONTACTS,FILES_ERROR,RECENTS,TUTORIAL,
                         match,field_pixels,deletion_pixels,difference,observed_keyboard,ERROR_BACK,score)
from group1_contract import parse_destination,destination_header,provider_negative,delete_observation,target_watchdogs
from group1_observations import browse_location,browse_selected,typed_text
from group1_folder_crud import lines_from_tsv,unique,empty_local
from panel_service_keyboard import matches_form,form_scores

def read_frame(directory,name):
    report=json.loads((directory/(name+".json")).read_text())
    w,h=SIZE
    if (report["width"],report["height"])!=(w,h):raise ValueError("unexpected frame size")
    data=(directory/(name+".png")).read_bytes()
    if data[:8]!=b"\x89PNG\r\n\x1a\n" or len(data)>32*1024*1024:raise ValueError("invalid PNG")
    at=8;chunks=[];header=None
    while at<len(data):
        if at+12>len(data):raise ValueError("truncated PNG")
        n=struct.unpack_from(">I",data,at)[0];tag=data[at+4:at+8]
        end=at+8+n
        if end+4>len(data):raise ValueError("truncated chunk")
        payload=data[at+8:end]
        if zlib.crc32(tag+payload)!=struct.unpack_from(">I",data,end)[0]:raise ValueError("PNG CRC")
        if tag==b"IHDR":header=struct.unpack(">2I5B",payload)
        if tag==b"IDAT":chunks.append(payload)
        at=end+4
        if tag==b"IEND":break
    if header!=(w,h,8,6,0,0,0) or not chunks:raise ValueError("unexpected PNG format")
    decoder=zlib.decompressobj()
    raw=decoder.decompress(b"".join(chunks),(4*w+1)*h+1)
    if len(raw)!=(4*w+1)*h or not decoder.eof:raise ValueError("invalid PNG scanout")
    stride=4*w+1
    if any(raw[i]!=0 for i in range(0,len(raw),stride)):raise ValueError("unexpected PNG filter")
    pixels=b"".join(raw[i+1:i+stride] for i in range(0,len(raw),stride))
    digest=hashlib.sha256(pixels).hexdigest()
    if digest!=report["frame_sha256"]:raise ValueError("scanout digest mismatch")
    return report,(w,h,report["sequence"],pixels,digest)

def check(directory,target,app_path,pid,post,crud_root=None):
    p=directory/"group1-panel"
    boot=(directory/"group1-boot.log").read_text(errors="replace")
    manifest=json.loads((directory/"group1-manifest.json").read_text())
    assertions={}
    def add(name,value):assertions[name]=bool(value)
    add("native-target",f"exec {app_path}: dyld " in boot)
    add("native-same-pid-survival",int(pid)>0 and int(post)>=35)
    add("all-scheduled-original-daemons",all(f'exec {v["executable"]}: dyld ' in boot for v in manifest["daemons"].values()))
    add("no-target-scene-watchdog",not target_watchdogs(boot,target))
    native=(directory/"group1-native.log").read_text(errors="replace") if (directory/"group1-native.log").exists() else ""
    if target!="account-keyboard":
        add("native-loopback-control",native.count("group1-control-connected=1")==1)
        add("native-request-received",native.count("group1-request-received=1")==1 and native.count("group1-original-home-ready=1")==1)
        add("native-no-failure","group1-failed=" not in native)
    if target=="provider":
        report,_=read_frame(p,"provider-trigger")
        add("provider-observed-before-request",report["pid"]==int(pid))
        add("provider-native-exec","exec /usr/local/bin/group1-native: dyld " in boot)
        expected=len(manifest["daemons"]["fileproviderd"]["mach_services"])
        add("provider-real-bootstrap",expected>0 and native.count(f"group1-provider-lookup-valid={expected}/{expected}")==1)
        add("provider-negative-control",provider_negative(native))
        scope="NEGATIVE CONTROL ONLY: actual service rejects a CLI without its own provider extension; positive domain access remains unverified"
    else:
        report,terminal=read_frame(p,"terminal")
        add("terminal-pid-and-target",report["pid"]==int(pid) and report["target"]==target)
        if target=="account-keyboard":
            for name in ("account-tap","manual-tap","focus-tap"):
                meta,_=read_frame(p,name);add(name,meta["pid"]==int(pid))
            empty,base=read_frame(p,"empty-keyboard")
            soft,sframe=read_frame(p,"software-a")
            a,aframe=read_frame(p,"typed-a")
            abc,bframe=read_frame(p,"typed-abc")
            add("actual-empty-form",matches_form(form_scores(*base[:2],base[3])) and not match(base,TUTORIAL))
            add("actual-native-keyboard-layout",observed_keyboard(sframe) is not None)
            add("exact-native-input-text",typed_text(base)=="" and typed_text(aframe)=="a" and typed_text(bframe)=="abc" and typed_text(terminal)=="")
            add("same-input-pid",all(x["pid"]==int(pid) for x in (empty,soft,a,abc)))
            add("software-insertion",difference(field_pixels(base),field_pixels(aframe))>=1.2)
            add("hardware-insertion",difference(field_pixels(aframe),field_pixels(bframe))>=.3)
            add("backspace-restoration",difference(field_pixels(base),field_pixels(terminal))<=.45)
            modes=report.get("delete_modes",[])
            add("three-observed-hid-deletions",modes==["hid"]*3)
            previous=bframe
            for i,mode in enumerate(modes):
                if i>=3 or mode not in ("hid","touch"):
                    add("valid-delete-mode",False);break
                before_meta,before_frame=read_frame(p,f"delete-{i+1}-{mode}")
                after_meta,after_frame=read_frame(p,f"delete-result-{i+1}")
                add(f"observed-deletion-{i+1}",before_meta["pid"]==after_meta["pid"]==int(pid)
                    and after_meta["mode"]==mode and before_frame[2]>=previous[2]
                    and delete_observation(i,after_frame[2],before_frame[2],typed_text(after_frame),
                        difference(deletion_pixels(before_frame),deletion_pixels(after_frame))))
                previous=after_frame
            add("different-insertion-frame",len({base[-1],aframe[-1],bframe[-1]})==3)
            scope="actual native touchscreen and HID insertion and observed deletion; touchscreen fallback does not pass HID gate; intermediate deletion frame requires review"
        else:
            trigger,_=read_frame(p,"launch-trigger")
            add("rendered-home-launch",len(trigger["home_scores"])==3 and max(trigger["home_scores"])<=12)
            bundle={"contacts":"com.apple.MobileAddressBook","files":"com.apple.DocumentsApp"}[target]
            add("ordinary-native-launch",native.count("group1-native-bundle-request="+bundle)==1 and native.count("group1-native-bundle-returned=1")==1)
            local=(directory/("local-"+target+".log")).read_text(errors="replace")
            add("native-local-api",check_local(target,local)["passed"])
            if target=="contacts":
                add("actual-contacts-empty-list",match(terminal,CONTACTS))
                scope="native Contacts stable empty-list UI and authorization-status API; no contacts data access"
            else:
                loc,lframe=read_frame(p,"local-location-tap")
                before=browse_location(lframe)
                add("actual-browse-and-local-row",before is not None and loc["pid"]==int(pid) and tuple((loc["x"],loc["y"]))==before[0] and loc["browse_scores"]==before[1])
                local_frame,dframe=read_frame(p,"local-destination")
                add("actual-destination-frame",local_frame["pid"]==int(pid) and (dframe[-1]==terminal[-1] or crud_root is not None) and destination_header(dframe) is not None and destination_header(dframe)!=destination_header(lframe))
                labels=parse_destination((p/"local-destination.tsv").read_text(),*SIZE)
                add("actual-local-destination-labels",labels["passed"] and report["local_labels"]==labels)
                add("changed-local-screen",terminal[-1]!=lframe[-1] and not match(terminal,RECENTS) and not match(terminal,FILES_ERROR) and browse_location(terminal) is None and not browse_selected(terminal))
                scope="native Files local location and meaningful listing plus local Foundation CRUD; not GUI CRUD or cloud synchronization"
                if crud_root is not None:
                    scope="native Files local folder creation and deletion, visual and host filesystem evidence; not file editing or registered cloud provider access"
                    fixture=report.get("fixture","")
                    add("folder-crud-requested",report.get("folder_crud") is True and re.fullmatch(r"idrd[a-z]{6}",fixture) is not None)
                    phases=("baseline","menu-tap","new-folder","name-editor","commit","created","folder-long-press","delete","deleted")
                    frames={phase:read_frame(p,"crud-"+phase) for phase in phases}
                    add("folder-same-pid",all(m["pid"]==int(pid) and m["fixture"]==fixture for m,_ in frames.values()))
                    seq=[frames[n][1][2] for n in phases]
                    add("folder-ordered-actions",seq[0]==seq[1] and seq[1]<seq[2]<seq[3]<seq[4]<seq[5]==seq[6]<seq[7]<seq[8]==terminal[2])
                    def labels_at(phase):
                        return lines_from_tsv((p/("crud-"+phase+".tsv")).read_text(),*SIZE)
                    add("folder-original-empty-listing",empty_local((p/"local-destination.tsv").read_text(),*SIZE) and frames["baseline"][0]["filesystem"]==[] and frames["baseline"][1][-1]==dframe[-1])
                    add("folder-new-menu-observed",unique(labels_at("new-folder"),"new folder",.07,.75) is not None)
                    add("folder-name-entered",unique(labels_at("name-editor"),"untitled folder",.08,.72) is not None and unique(labels_at("commit"),fixture,.08,.72) is not None)
                    add("folder-created-visible",unique(labels_at("created"),fixture,.18,.88) is not None)
                    add("folder-delete-menu-observed",unique(labels_at("delete"),"delete",.08,.94) is not None and unique(labels_at("delete"),fixture,.04,.90) is not None)
                    found=frames["created"][0]["filesystem"]
                    final=frames["deleted"][0]
                    safe=False
                    if isinstance(found,list) and len(found)==1 and isinstance(found[0],dict):
                        item=found[0];rel=Path(item.get("path",""))
                        root=Path(crud_root).resolve(strict=True)
                        path=root/rel
                        safe=not rel.is_absolute() and ".." not in rel.parts and rel.name.casefold()==fixture and (root/"private/var/mobile").resolve().is_relative_to(root) and path.parent.resolve().is_relative_to((root/"private/var/mobile").resolve()) and isinstance(item.get("ino"),int) and item["ino"]>0 and not os.path.lexists(path)
                    add("folder-created-and-original-path-removed",safe and final.get("created")==found[0] and final.get("filesystem_original_absent") is True)
                    add("folder-final-empty-listing",empty_local((p/"crud-deleted.tsv").read_text(),*SIZE) and frames["deleted"][1][-1]==terminal[-1])
                    add("folder-no-explicit-failure",not (p/"crud-failed.json").exists())
    result={"target":target,"passed":all(assertions.values()),"assertions":assertions,"scope":scope}
    if target=="provider":
        result["unregistered_caller_rejected"]=provider_negative(native)
        result["positive_domain_access_verified"]=False
        result["actual_callback_received"]=len(re.findall(r"^group1-provider-callback=1 domain=.* code=-?[0-9]+ count=-?[0-9]+$",native,re.M))==1
    return result

if __name__=="__main__":
    try:out=check(Path(sys.argv[1]),sys.argv[2],sys.argv[3],sys.argv[4],sys.argv[5],sys.argv[6] if len(sys.argv)==7 else None)
    except (OSError,ValueError,KeyError,IndexError,zlib.error) as e:
        out={"target":sys.argv[2],"passed":False,"error":str(e)}
        directory=Path(sys.argv[1])
        try:
            if (directory/"group1-panel/crud-failed.json").is_file():
                out["failure_stage"]="native-folder-crud"
            elif (directory/"group1-panel/local-loading-timeout.json").is_file():
                out["failure_stage"]="native-local-directory-still-loading"
            elif (directory/"group1-panel/local-selection-timeout.json").is_file():
                out["failure_stage"]="native-browse-selection-did-not-transition"
            elif (directory/"group1-panel/delete-timeout.json").is_file():
                out["failure_stage"]="native-backspace-no-confirmed-character-deletion"
            elif sys.argv[2] in ("account-keyboard","files","contacts"):
                boot=(directory/"group1-boot.log").read_text(errors="replace")
                watchdogs=target_watchdogs(boot,sys.argv[2])
                if watchdogs:
                    out["failure_stage"]={"account-keyboard":"native-settings-watchdog","files":"native-files-watchdog","contacts":"native-contacts-watchdog"}[sys.argv[2]]
                    out["watchdog_count"]=len(watchdogs)
            if (directory/"group1-panel/latest.json").is_file():
                out["last_panel_phase"]=json.loads((directory/"group1-panel/latest.json").read_text()).get("phase")
        except (OSError,ValueError,TypeError):
            pass
    print(json.dumps(out,indent=2,sort_keys=True));sys.exit(0 if out["passed"] else 1)
