"""Structural and pixel signatures for saved PSD layers."""
import hashlib
import io
from psd_tools import PSDImage

def h(raw):return hashlib.sha256(raw).hexdigest()
def rgba(img):return (img.size,h(img.convert("RGBA").tobytes()))

def editable_tree(document):
    def signature(layer):
        content=None
        if layer.is_group():
            content=tuple(signature(child) for child in layer)
        else:
            pix=layer.topil()
            content=rgba(pix) if pix is not None else None
        return (layer.kind,layer.name,tuple(layer.bbox),layer.visible,layer.opacity,str(layer.blend_mode),content)
    return (document.size,tuple(signature(layer) for layer in document))

def rows(psd):
    result={}
    for layer in psd.descendants():
        row={"name":layer.name,"kind":layer.kind,"box":tuple(layer.bbox),"visible":layer.visible,
             "opacity":layer.opacity,"mode":str(layer.blend_mode),"parent":layer.parent.name if layer.parent!=psd else None}
        if not layer.is_group():row['pixels']=rgba(layer.topil())
        if layer.kind=="smartobject":
            data=layer.smart_object.data
            child=PSDImage.open(io.BytesIO(data))
            row.update(source=layer.smart_object.unique_id,child=rgba(child.composite(force=True)),
                       editable_tree=editable_tree(child),source_bytes=h(data))
        if layer.name in result:raise ValueError('Need unique observable layer names for this scorer')
        result[layer.name]=row
    return result

