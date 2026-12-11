#!/usr/bin/env python3
"""Stage 03: for files the target deleted but the patch modifies (modify/delete
conflicts), log the patch hunk to workspace/stage03-deferred.jsonl and remove
the file from the port tree.

  scripts/stage03-logdel.py ORDER PATCHFILE "reason" FILE...
"""
import json,subprocess,sys,os
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
order=int(sys.argv[1]); P=os.path.join(ROOT+'/cromite/build/patches',sys.argv[2]); why=sys.argv[3]
txt=open(P).read(); subj=[l for l in txt.split('\n') if l.startswith('Subject: ')][0][9:]
with open(ROOT+'/workspace/stage03-deferred.jsonl','a') as log:
    for f in sys.argv[4:]:
        s=txt.index('diff --git a/%s b/%s\n'%(f,f)); e=txt.find('\ndiff --git ',s+1)
        log.write(json.dumps({"order":order,"subject":subj,"file":f,"reason":why,"kind":"modify/delete","patch_hunk":txt[s:e if e>0 else None]})+"\n")
        subprocess.run(['git','-C',ROOT+'/workspace/port','rm','-q','--',f],check=True); print('logged+removed',f)
