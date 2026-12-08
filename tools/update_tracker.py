#!/usr/bin/env python3
"""Build a local job tracker from JSON; preserve existing notes by stable job ID."""
import argparse
import csv
import html
import io
import json
import os
import tempfile
from pathlib import Path

FIELDS = ['id','company','title','req_id','url','location','season_type','research_type','checked_at','manual_notes']

def atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.tracker-')
    try:
        with os.fdopen(fd,'w',encoding='utf-8',newline='') as f:
            f.write(text); f.flush(); os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name): os.unlink(name)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--jobs',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    jobs=json.loads(a.jobs.read_text())
    if not isinstance(jobs,list): raise ValueError('Expected a list of jobs')
    old=a.output/'tracker.csv'
    notes={}
    if old.exists():
        with old.open(encoding='utf-8-sig',newline='') as f:
            notes={r['id']:r.get('manual_notes','') for r in csv.DictReader(f)}
    rows=[];seen=set()
    for job in jobs:
        key=job.get('id')
        if not key or key in seen: raise ValueError('Missing or duplicate stable job ID')
        seen.add(key)
        row={k:job.get(k,'') for k in FIELDS}
        row['manual_notes']=notes.get(key,row['manual_notes'])
        rows.append(row)
    buf=io.StringIO(newline=''); w=csv.DictWriter(buf,fieldnames=FIELDS); w.writeheader()
    for row in rows:
        w.writerow({k:("'"+str(v) if str(v).startswith(('=','+','-','@')) else v) for k,v in row.items()})
    atomic(old,'\ufeff'+buf.getvalue())
    header=''.join('<th>'+html.escape(k)+'</th>' for k in FIELDS)
    body=''
    for row in rows:
        cells=[]
        for k in FIELDS:
            value=str(row[k] or '')
            cell=html.escape(value)
            if k=='url' and value.startswith(('https://','http://')):
                cell='<a target="_blank" rel="noopener noreferrer" href="'+html.escape(value,quote=True)+'">Open posting</a>'
            cells.append('<td>'+cell+'</td>')
        body+='<tr>'+''.join(cells)+'</tr>'
    document='<!doctype html><meta charset="utf-8"><title>Job tracker</title><style>body{font:14px system-ui;margin:32px;color:#233b50}table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:12px;border-bottom:1px solid #ddd}th{background:#f2f2f2;position:sticky;top:0}a{color:#336b87}</style><h1>Job tracker</h1><p>Historical observations. Check the current posting before applying.</p><table><thead><tr>'+header+'</tr></thead><tbody>'+body+'</tbody></table>'
    atomic(a.output/'tracker.html',document)
    print(json.dumps({'roles':len(rows),'output':str(a.output)}))

if __name__=='__main__': main()
