"""Independent workbook outcome checker for the two registered public workbooks."""
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
import json
import sys

def targets(task,book):
    sh=book.active
    if task=="147-48":
        groups=[];group=[]
        for row in range(1,sh.max_row+1):
            v=sh.cell(row,1).value
            if v is None:
                if group:groups.append(group);group=[]
            else:group.append(v)
        if group:groups.append(group)
        return {get_column_letter(3+j)+str(i+1):v for i,vals in enumerate(groups) for j,v in enumerate(vals)}
    if task=="440-24":
        return {"B"+str(i):sh["H"+str(i)].value for i in range(3,sh.max_row+1) if sh["H"+str(i)].value is not None}
    raise ValueError("Unregistered task")

def grade(task,source,candidate,native,submitted):
    before=load_workbook(source);after=load_workbook(candidate);observed=load_workbook(native,data_only=True)
    try:
        expected=targets(task,before)
        hits=sum(observed.active[k].value==v for k,v in expected.items())
        keep=before.sheetnames==after.sheetnames
        with ZipFile(source) as a,ZipFile(candidate) as b:
            keep=keep and set(a.namelist())==set(b.namelist()) and all(a.read(n)==b.read(n) for n in a.namelist() if not n.startswith("xl/worksheets/sheet"))
        changes=[]
        for sh in before.worksheets:
            other=after[sh.title];keys=set(sh._cells)|set(other._cells)
            for key in keys:
                x=sh.cell(*key);y=other.cell(*key)
                valid=(x.coordinate in expected and sh==before.active)
                if x.style_id!=y.style_id or (not valid and x.value!=y.value):changes.append([sh.title,x.coordinate])
        keep=bool(keep and not changes)
        return {"requested":len(expected),"correct":hits,"protected":keep,"protected_violations":changes,
                "native_reopened":True,"submitted":submitted,"strict_pass":bool(submitted and hits==len(expected) and keep)}
    finally:before.close();after.close();observed.close()
