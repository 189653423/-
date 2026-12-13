#!/usr/bin/env python3
"""Trace the actual installer calls in the media acceptance build only."""
import sys
from pathlib import Path
p=Path(sys.argv[1])
s=p.read_text()
old='''  report(@"moving", nil);
  NSError* err = nil;
  NSURL* bundle = container(@"MCMAppContainer", bundleID, &err);
  if (!bundle || !container(@"MCMAppDataContainer", bundleID, &err))
    return [NSString stringWithFormat:@"No container for it: %@", err.localizedDescription];
  LSApplicationWorkspace* ws = [NSClassFromString(@"LSApplicationWorkspace") defaultWorkspace];
  return replaceInstall(entry, bundle.path, bundleID, apps[0], [ws applicationIsInstalled:bundleID],
                        info, rebuildRegistration, report);'''
new='''  report(@"moving", nil);
  NSError* err = nil;
  fprintf(stderr,"installer: MCM bundle begin\\n"); fflush(stderr);
  NSURL* bundle = container(@"MCMAppContainer", bundleID, &err);
  fprintf(stderr,"installer: MCM bundle end %d\\n",bundle != nil); fflush(stderr);
  fprintf(stderr,"installer: MCM data begin\\n"); fflush(stderr);
  NSURL* data = bundle ? container(@"MCMAppDataContainer", bundleID, &err) : nil;
  fprintf(stderr,"installer: MCM data end %d\\n",data != nil); fflush(stderr);
  if (!bundle || !data)
    return [NSString stringWithFormat:@"No container for it: %@", err.localizedDescription];
  fprintf(stderr,"installer: LS workspace begin\\n"); fflush(stderr);
  LSApplicationWorkspace* ws = [NSClassFromString(@"LSApplicationWorkspace") defaultWorkspace];
  fprintf(stderr,"installer: LS workspace end; lookup begin\\n"); fflush(stderr);
  BOOL installed = [ws applicationIsInstalled:bundleID];
  fprintf(stderr,"installer: LS lookup end; replaceInstall begin\\n"); fflush(stderr);
  return replaceInstall(entry, bundle.path, bundleID, apps[0], installed,
                        info, rebuildRegistration, report);'''
assert s.count(old)==1, "Installer source changed; re-audit trace anchors"
p.write_text('#include <stdio.h>\n'+s.replace(old,new))
