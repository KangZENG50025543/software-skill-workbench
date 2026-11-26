"""Bounded spreadsheet operations on ordinary XLSX cells with LibreOffice readback."""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, BadZipFile
import math
import os
import posixpath
import re
import shutil
import subprocess
import sys

from lxml import etree as ET
from openpyxl import load_workbook
from openpyxl.formula.translate import Translator
from openpyxl.utils.cell import coordinate_to_tuple, get_column_letter, range_boundaries

S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
P = "{http://schemas.openxmlformats.org/package/2006/relationships}"
XML = "{http://www.w3.org/XML/1998/namespace}"
CELL = re.compile(r"^[A-Z]{1,3}[1-9][0-9]{0,6}$")
BLOCKED_FORMULA = re.compile(r"(?:WEBSERVICE|FILTERXML|HYPERLINK|DDE|RTD|CALL|REGISTER\.ID|IMAGE)\s*\(|\||\[|(?:file|https?|ftp):", re.I)
MAX_CELLS = 256

def bytehash(path):
    from hashlib import sha256
    return sha256(Path(path).read_bytes()).hexdigest()

def parse(raw):
    return ET.fromstring(raw, ET.XMLParser(resolve_entities=False, no_network=True))

def sheets(z):
    book = parse(z.read("xl/workbook.xml"))
    rel = parse(z.read("xl/_rels/workbook.xml.rels"))
    targets = {e.get("Id"): e.get("Target") for e in rel}
    result = {}
    for sh in book.findall(".//" + S + "sheet"):
        dest = targets[sh.get(R + "id")]
        result[sh.get("name")] = dest.lstrip("/") if dest.startswith("/") else posixpath.normpath(posixpath.join("xl", dest))
    return result

def validate_input(path):
    if path.suffix.lower() != ".xlsx" or path.stat().st_size > 32*1024*1024:
        raise ValueError("Use an ordinary .xlsx file of at most 32 MiB")
    with ZipFile(path) as z:
        if sum(i.file_size for i in z.infolist()) > 80*1024*1024 or len(set(z.namelist())) != len(z.namelist()):
            raise ValueError("Workbook exceeds expansion limits or has duplicate parts")
        for n in z.namelist():
            low = n.lower()
            if any(word in low for word in ("vbaproject", "externallinks/", "embeddings/", "connections.xml", "querytables/", "activex/", "tables/", "_xmlsignatures/")):
                raise ValueError("Unsupported linked, executable, table, or signed workbook part")
            if low.endswith(".rels") and any(e.get("TargetMode") == "External" for e in parse(z.read(n))):
                raise ValueError("External package relationships are unsupported")
        for part in sheets(z).values():
            root = parse(z.read(part))
            if root.find(S+"sheetProtection") is not None:
                raise ValueError("Protected worksheet is unsupported")
            for f in root.iter(S+"f"):
                if BLOCKED_FORMULA.search(f.text or ""):
                    raise ValueError("Linked formula cannot be opened in this adapter")

def rect(value):
    limits = range_boundaries(value.upper())
    a,b,c,d = limits
    if None in limits or not 1 <= a <= c <= 16384 or not 1 <= b <= d <= 1048576 or (c-a+1)*(d-b+1)>MAX_CELLS:
        raise ValueError("Range must contain 1–256 cells")
    return limits

def view(path, sheet=None, area=None):
    book = load_workbook(path, read_only=True, data_only=False)
    try:
        if sheet is None:
            return [{"sheet":s.title,"rows":s.max_row,"columns":s.max_column} for s in book.worksheets]
        a,b,c,d = rect(area)
        return [[v.isoformat() if hasattr(v,"isoformat") else v for v in row] for row in book[sheet].iter_rows(
            min_col=a,min_row=b,max_col=c,max_row=d,values_only=True)]
    finally:
        book.close()

def set_cell(data, coordinate, value):
    if not CELL.fullmatch(coordinate):
        raise ValueError("Invalid A1 address")
    r,c = coordinate_to_tuple(coordinate)
    rect(coordinate)
    row = data.find(f"{S}row[@r='{r}']")
    if row is None:
        row=ET.Element(S+"row",r=str(r))
        index=next((i for i,v in enumerate(data) if int(v.get("r","0"))>r),len(data))
        data.insert(index,row)
    cell=row.find(f"{S}c[@r='{coordinate}']")
    if cell is None:
        cell=ET.Element(S+"c",r=coordinate)
        index=next((i for i,v in enumerate(row) if v.tag!=S+"c" or coordinate_to_tuple(v.get("r"))[1]>c),len(row))
        row.insert(index,cell)
    old=cell.find(S+"f")
    if old is not None and old.get("t") in {"shared","array","dataTable"}:
        raise ValueError("Unsupported formula group")
    for e in list(cell):
        if e.tag in [S+"v",S+"is",S+"f"]:cell.remove(e)
    cell.attrib.pop("t",None)
    if value is None:return
    if type(value) is bool:
        cell.set("t","b");ET.SubElement(cell,S+"v").text="1" if value else "0"
    elif isinstance(value,(int,float)) and math.isfinite(value):
        ET.SubElement(cell,S+"v").text=str(value)
    elif isinstance(value,str) and len(value)<=32767:
        if value.startswith("="):
            if len(value)==1 or BLOCKED_FORMULA.search(value):
                raise ValueError("Unsupported formula")
            ET.SubElement(cell,S+"f").text=value[1:]
        else:
            cell.set("t","inlineStr")
            node=ET.SubElement(ET.SubElement(cell,S+"is"),S+"t");node.set(XML+"space","preserve");node.text=value
    else:raise ValueError("Expected a text, native number, null or boolean value")

def replace_parts(path, parts):
    with TemporaryDirectory(dir=path.parent) as tmp:
        dest=Path(tmp)/"copy.xlsx"
        with ZipFile(path) as z,ZipFile(dest,"w") as out:
            for info in z.infolist():
                out.writestr(info,parts.get(info.filename,z.read(info.filename)))
        os.replace(dest,path)

def edit(path, action):
    sheet=action["sheet"]; op=action["op"]
    if op=="write":
        entries=action["cells"]
        if not isinstance(entries,dict) or not 0<len(entries)<=MAX_CELLS:raise ValueError("write requires 1–256 named cells")
    elif op=="fill":
        a,b,c,d=rect(action["range"]);first=get_column_letter(a)+str(b)
        formula=action["formula"]
        if not isinstance(formula,str) or not formula.startswith("="):raise ValueError("Supply a formula")
        translator=Translator(formula,origin=first)
        entries={get_column_letter(x)+str(y):translator.translate_formula(get_column_letter(x)+str(y))
                 for y in range(b,d+1) for x in range(a,c+1)}
    elif op=="copy_values":
        a,b,c,d=rect(action["source"]);start=action["dest"].upper();rect(start)
        dy,dx=coordinate_to_tuple(start)
        book=load_workbook(path,read_only=True,data_only=False)
        try:
            rows=book[sheet].iter_rows(min_row=b,min_col=a,max_row=d,max_col=c,values_only=True)
            entries={}
            for ri,row in enumerate(rows):
                for ci,val in enumerate(row):
                    if isinstance(val,str) and val.startswith("="):raise ValueError("copy_values accepts literal source cells only")
                    entries[get_column_letter(dx+ci)+str(dy+ri)]=val
        finally:book.close()
    else:raise ValueError("Unknown edit")
    with ZipFile(path) as z:
        part=sheets(z)[sheet]; root=parse(z.read(part));data=root.find(S+"sheetData")
        if data is None:raise ValueError("Missing sheetData")
        merged=root.findall("./"+S+"mergeCells/"+S+"mergeCell")
        for addr,value in entries.items():
            coordinate=addr.upper();r,c=coordinate_to_tuple(coordinate)
            for m in merged:
                a,b,e,f=range_boundaries(m.get("ref"))
                if a<=c<=e and b<=r<=f and (r,c)!=(b,a):raise ValueError("Cannot overwrite a merged-cell follower")
            set_cell(data,coordinate,value)
        dim=root.find(S+"dimension")
        if dim is not None:
            old=range_boundaries(dim.get("ref"));coords=[coordinate_to_tuple(a) for a in entries]
            left=min(old[0],min(x[1] for x in coords));right=max(old[2],max(x[1] for x in coords))
            top=min(old[1],min(x[0] for x in coords));bottom=max(old[3],max(x[0] for x in coords))
            dim.set("ref",f"{get_column_letter(left)}{top}:{get_column_letter(right)}{bottom}")
    replace_parts(path,{part:ET.tostring(root,encoding="UTF-8",xml_declaration=True,standalone=True)})
    return {"edited_cells":len(entries),"sheet":sheet}

def recalculate(source, dest):
    bridge=os.environ.get("CALC_RECALC_BRIDGE")
    if bridge:
        subprocess.run([sys.executable,"-B",bridge,str(source),str(dest)],check=True,capture_output=True,timeout=150)
    else:
        exe=os.environ.get("SOFFICE_PATH") or shutil.which("soffice") or shutil.which("libreoffice")
        if not exe:
            win=Path(os.environ.get("ProgramFiles","C:/Program Files"))/"LibreOffice/program/soffice.com"
            if win.is_file():exe=str(win)
        if not exe:raise ValueError("LibreOffice Calc required. Set SOFFICE_PATH to the installed executable.")
        with TemporaryDirectory(dir=dest.parent) as tmp:
            tmp=Path(tmp)
            subprocess.run([str(exe),"-env:UserInstallation="+(tmp/"profile").as_uri(),"--headless","--nologo",
                            "--nodefault","--norestore","--convert-to","xlsx:Calc MS Excel 2007 XML","--outdir",str(tmp),str(source)],
                           capture_output=True,check=True,timeout=120)
            shutil.copyfile(tmp/source.name,dest)
    if not dest.is_file():raise ValueError("Native Calc emitted no result")
    names=view(dest)
    if [s["sheet"] for s in names]!=[s["sheet"] for s in view(source)]:raise ValueError("Calc readback changed the sheet list")
    return {"reopened":True,"sheets":names,"input_sha256":bytehash(source),"native_output_sha256":bytehash(dest)}
