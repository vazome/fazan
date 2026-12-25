import os,re
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from geo import *
W=os.path.dirname(os.path.abspath(__file__)); B=os.path.dirname(W)
PINK,ROSE,GREEN,RED,SLIP='#F2B6BC','#CF7484','#12382F','#D92B2B','#FCF5F5'
def aff(d,k=1.08,ox=222,oy=236,dx=16,dy=0):
    i=[0]
    def f(m):
        o,t=((oy,dy) if i[0]%2 else (ox,dx)); i[0]+=1
        return n((float(m[0])-o)*k+o+t)
    return re.sub(r'-?\d+\.?\d*',f,d)
HEAD=aff('M86 151C94 133 108 122 126 119C137 80 170 56 210 56C234 56 253 63 267 75L303 66C301 94 286 112 279 134C273 158 275 188 284 212Q216 243 146 235C153 214 151 195 139 182C126 164 107 153 86 151z')
FACE=aff('M131 131C139 103 163 85 192 86C222 87 237 109 233 137C229 167 204 185 182 175C159 164 154 145 131 131z')
RING=aff('M146 235Q216 243 284 212L294 239Q220 274 138 262z')
q=lambda s:tuple(tuple(map(float,p.split())) for p in aff(s).split('|'))
(A,Br)=q('138 262|294 239')
L=[(A,(114,286),(104,316),(104,352)),((104,352),(104,380),(104,406),(104,432))]
R=[(Br,(330,300),(366,356),(436,384)),((436,384),(436,400),(436,416),(436,432))]
rect=lambda x,y,w,h:f'M{n(x)} {n(y)}h{n(w)}v{n(h)}h{n(-w)}z'
def body():
    a,b=cut(L,0,304),cut(R,0,304)
    c=aff('220 274')
    return 'M'+P(a[0][0])+f'Q{c} '+P(b[0][0])+'C'+' '.join(map(P,b[0][1:]))+'L'+P(a[-1][3])+'C'+' '.join(map(P,(a[0][2],a[0][1],a[0][0])))+'z'+band(L,R,320,368)
TAIL=rect(104,384,232,48)+rect(352,384,64,48)+rect(432,384,80,48)
ex,ey=201,119
def dot(r,sw=0): return f'M{n(ex-r)} {n(ey)}a{r} {r} 0 1 {sw} {2*r} 0a{r} {r} 0 1 {sw} {-2*r} 0z'
BIRD=f'<path fill="{SLIP}" d="{RING}"/><path fill="{GREEN}" d="{HEAD}{body()}{TAIL}"/><path fill="{RED}" d="{FACE}"/><path fill="{GREEN}" d="{dot(11)}"/>'
def svg(vb,b): return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}"><title>Fazan</title>{b}</svg>\n'
def save(p,s): open(f'{B}/{p}','w').write(s)
save('assets/icon.svg',svg('0 0 512 512',f'<path fill="{PINK}" d="M0 0h512v512H0z"/>'+BIRD))
MONO=lambda c:svg('0 0 512 512',f'<path fill="{c}" fill-rule="evenodd" d="{HEAD}{FACE}{dot(11)}{body()}{TAIL}"/>')
save('assets/icon-mono.svg',MONO(ROSE)); save('assets/icon-mono-light.svg',MONO(GREEN)); save('assets/icon-mono-dark.svg',MONO(PINK))
save('assets/icon-16.svg',svg('0 0 16 16',f'<path fill="{PINK}" d="M0 0h16v16H0z"/><path fill="{SLIP}" d="M5 7h4v1H5z"/><path fill="{GREEN}" d="M2 5C2.4 4 3 3.6 4 3.5C4.2 2 5.3 1 7 1C7.9 1 8.5 1.3 9 1.8L10 1.6C10 2.8 9 3.4 9 5V7H5V6C4.4 5.3 3.4 5 2 5zM4.6 8H9.2L10.8 10H3.6zM3 11h8v2H3zM12 11h4v2h-4z"/><path fill="{RED}" d="M5 3h3v3H6V5H5z"/>'))
f700=None
def word(txt,wght,cap,x0,base,track=0):
    f=instantiateVariableFont(TTFont(W+'/font/Besley.ttf'),{'wght':wght}); gs=f.getGlyphSet(); cm=f.getBestCmap()
    s=cap/f['OS/2'].sCapHeight; x=x0; d=''
    for c in txt:
        g=cm[ord(c)]; p=SVGPathPen(gs,ntos=n); gs[g].draw(TransformPen(p,(s,0,0,-s,x,base))); d+=p.getCommands(); x+=gs[g].width*s+track-(8 if c=='F' else 0)
    return d,x-track
def tail(x0,x1,y0=384,h=48,tip=7,gap=16,N=7,r=1.13):
    k=(x1-x0-gap*(N-1))/sum(r**i for i in range(N)); d='';x=x0
    top=lambda x:y0+(h-tip)*(x-x0)/(x1-x0)
    for i in range(N):
        e=x+k*r**i; d+=f'M{n(x)} {n(top(x))}L{n(e)} {n(top(e))}V{y0+h}H{n(x)}z'; x=e+gap
    return d
w,x1=word('Fazan',700,232,560,362,4); x1=round(x1)
for nme,ink in(('logo',GREEN),('logo-dark',PINK)):
    save(f'assets/{nme}.svg',svg(f'0 0 {x1} 512',f'<rect width="512" height="512" rx="96" fill="{PINK}"/>{BIRD}<path fill="{ink}" d="{w}{tail(528,x1)}"/>'))
line,_=word('Hunt down the right version of the law',480,37,560,520,1.2)
x0=66; k=1080/(x1-x0)
save('design/social.svg',svg('0 0 1280 640',f'<path fill="{PINK}" d="M0 0h1280v640H0z"/><g transform="translate({100-x0*k:.1f} {320-285*k:.1f}) scale({k:.4f})">{BIRD}<path fill="{GREEN}" d="{w}{tail(528,x1)}{line}"/></g>'))
