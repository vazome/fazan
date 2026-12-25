"""Draws the icon, the logo and the social image. Run: design/build.sh"""
import os
from pathops import Path,PathOp,op,LineCap,LineJoin
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.svgLib.path import parse_path
W=os.path.dirname(os.path.abspath(__file__)); OUT=os.path.dirname(W)+'/assets'
GREEN,CREAM,RED='#12382F','#FCF5F5','#D92B2B'
RED2='#E8423E' # red on dark: 3.2 on GREEN, where RED has only 2.65
n=lambda v:f'{v:.1f}'.rstrip('0').rstrip('.').replace('-0','0') if abs(v)<.05 else f'{v:.1f}'.rstrip('0').rstrip('.')
# the bird, looking right, in its own units; beak tip at (271,160)
HEAD='M271 160C261 133 238 115 212 113C199 64 158 34 108 34C60 34 24 69 21 119C20 154 25 196 15 229Q100 268 188 258C179 232 181 208 196 192C210 169 240 154 271 160z'
BUST='M270 262Q236 286 198 292Q95 306 2 263Q-50 320 -60 520H270z'
FACE='M135 72C168 72 189 95 189 129C189 172 158 204 110 214L104 199C125 190 136 179 139 165C104 169 80 149 80 120C80 92 104 72 135 72z'
def path(d,t=(1,0,0,1,0,0)):
    p=Path(); parse_path(d,TransformPen(p.getPen(glyphSet=None),t)); return p
def rect(x,y,X,Y): return path(f'M{x} {y}H{X}V{Y}H{x}z')
def dot(x,y,r):
    k=r*.5523; return path(f'M{x-r} {y}C{x-r} {y-k} {x-k} {y-r} {x} {y-r}C{x+k} {y-r} {x+r} {y-k} {x+r} {y}C{x+r} {y+k} {x+k} {y+r} {x} {y+r}C{x-k} {y+r} {x-r} {y+k} {x-r} {y}z')
def U(*ps):
    r=ps[0]
    for p in ps[1:]: r=op(r,p,PathOp.UNION)
    return r
sub=lambda a,b:op(a,b,PathOp.DIFFERENCE); both=lambda a,b:op(a,b,PathOp.INTERSECTION)
def d(p,k=1,dx=0,dy=0):
    pen=SVGPathPen(None,ntos=n); p.draw(TransformPen(pen,(k,0,0,k,dx,dy))); return pen.getCommands()
def mark(y0=6,y1=506,text=True):
    """ink, red line, face, eye; the red line runs from y0 to y1; text: draw the lines of the pad"""
    w,h,b,s=270,347,15,.95; top=256-h/2; E=6+w; I=E-b
    x,y=E-224*s,top+h*.47-160*s; t=(s,0,0,s,x,y)
    photo=rect(6+b,top+b,I,top+h-b); head=path(HEAD,t)
    halo=path(HEAD,t); halo.stroke(28*s,LineCap.BUTT_CAP,LineJoin.MITER_JOIN,4); right=rect(I-1,top,600,top+h); halo=both(U(halo,head),right)
    lines=U(*(rect(x+271*s+22,top+i*63,(512 if i<5 else 440),top+i*63+32) for i in range(6)))
    ink=U(sub(rect(6,top,E,top+h),photo),both(U(head,path(BUST,t)),rect(6+b-1,top+b-1,I+1,top+h-b+1)),*([lines] if text else []))
    ink=U(sub(ink,halo),both(head,right)); eye=dot(x+135*s,y+119*s,16*s)
    return sub(ink,eye),sub(rect(E+12,y0,E+30,y1),halo),sub(path(FACE,t),eye),eye
def word(txt,wght,cap,x0,base,track):
    f=instantiateVariableFont(TTFont(W+'/font/Besley.ttf'),{'wght':wght}); gs=f.getGlyphSet(); cm=f.getBestCmap()
    k=cap/f['OS/2'].sCapHeight; x=x0; r=''
    for c in txt:
        p=SVGPathPen(gs,ntos=n); gs[cm[ord(c)]].draw(TransformPen(p,(k,0,0,-k,x,base))); r+=p.getCommands(); x+=gs[cm[ord(c)]].width*k+track-(8 if c=='F' else 0)
    return r,x-track
def svg(vb,b): return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}"><title>Fazan</title>{b}</svg>\n'
def save(name,s): open(f'{OUT}/{name}','w').write(s)
fill=lambda c,p:f'<path fill="{c}" d="{p}"/>'
K=512/632; ic=lambda p:d(p,K,60*K,60*K)
ink,line,face,eye=mark(-60,572); ground='M0 0h512v512H0z'
save('icon.svg',svg('0 0 512 512',fill(GREEN,ground)+fill(CREAM,ic(ink))+fill(RED2,ic(line)+ic(face))))
one=U(sub(ink,path(d(face))),eye) # one colour: the face becomes a hole with the eye in it
ink,line,face,eye=mark()
one=U(sub(ink,face),eye,line)
for name,c in(('icon-mono','#CF7484'),('icon-mono-light',GREEN),('icon-mono-dark',CREAM)): save(name+'.svg',svg('0 0 512 512',fill(c,d(one))))
name,x1=word('Fazan',700,232,600,372,4); x1=round(x1)
for f,c,r in(('logo',GREEN,RED),('logo-dark',CREAM,RED2)): save(f+'.svg',svg(f'0 0 {x1} 512',fill(c,d(ink)+name)+fill(r,d(line)+d(face))))
# 16 px: only the head and the red line, on the pixel grid
save('icon-16.svg',svg('0 0 16 16',fill(GREEN,'M0 0h16v16H0z')+fill(RED2,'M11 0h2v5h-2zM11 10h2v6h-2z')+fill(CREAM,'M1 12V7C1 3.5 3 1 6 1C8.7 1 10.4 2.6 10.8 5.4C12.8 5.6 14.2 6.7 15 9C12.8 8.4 11 9.4 10 11V12zM1 13H10V16H1z')+fill(RED2,'M4 4H8V9H7V10H5V9H6V8H4z')+fill(GREEN,'M6 5h1v1h-1z')))
# social image: the card is the pad, so the red line runs from edge to edge
k=1080/(x1-6); X,Y=100-6*k,320-256*k; ink,line,face,eye=mark(-Y/k,(640-Y)/k)
save('../design/social.svg',svg('0 0 1280 640',fill(GREEN,'M0 0h1280v640H0z')+f'<g transform="translate({X:.1f} {Y:.1f}) scale({k:.4f})">'+fill(CREAM,d(ink)+name)+fill(RED2,d(line)+d(face))+'</g>'))
