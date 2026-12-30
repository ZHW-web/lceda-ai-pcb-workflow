import sys
from PIL import Image, ImageDraw as D
src=sys.argv[6] if len(sys.argv)>6 else 'z1.png'
im=Image.open(src).convert('RGB'); W,H=im.size; px=im.load()
xs=[];ys=[]
for y in range(0,H,2):
    for x in range(0,W,2):
        r,g,b=px[x,y]
        if r>110 and b>110 and g<90 and abs(r-b)<120:
            xs.append(x); ys.append(y)
px0,px1,py0,py1=min(xs),max(xs),min(ys),max(ys)
sx=(px1-px0)/3150.0; sy=(py1-py0)/2362.0
x0,x1,y0,y1=map(float,sys.argv[1:5]); out=sys.argv[5]
l=int(px0+x0*sx); r=int(px0+x1*sx); b=int(py1-y0*sy); t=int(py1-y1*sy)
crop=im.crop((l,t,r,b))
K=3.0
crop=crop.resize((int(crop.size[0]*K),int(crop.size[1]*K)), Image.LANCZOS)
d=D.Draw(crop)
def X(x): return int((px0+x*sx-l)*K)
def Y(y): return int((py1-y*sy-t)*K)
for gx in range(int(x0//100)*100, int(x1)+1, 100):
    if gx<x0: continue
    d.line([(X(gx),0),(X(gx),crop.size[1])], fill=(70,70,70), width=1)
    d.text((X(gx)+2,2), str(gx), fill=(170,170,170))
for gy in range(int(y0//100)*100, int(y1)+1, 100):
    if gy<y0: continue
    d.line([(0,Y(gy)),(crop.size[0],Y(gy))], fill=(70,70,70), width=1)
    d.text((2,Y(gy)-11), str(gy), fill=(170,170,170))
crop.save(out); print('saved',out,crop.size, 'cal', round(sx,4), round(sy,4))
