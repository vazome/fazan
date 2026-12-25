# cut a body, given as a left and a right chain of cubics running downwards, into horizontal bands
def split(p,t):
    l=lambda a,b:(a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t)
    a,b,c=l(p[0],p[1]),l(p[1],p[2]),l(p[2],p[3]); d,e=l(a,b),l(b,c); f=l(d,e)
    return (p[0],a,d,f),(f,e,c,p[3])
def at(p,y):
    lo,hi=0,1
    for _ in range(50):
        m=(lo+hi)/2; lo,hi=(m,hi) if split(p,m)[0][3][1]<y else (lo,m)
    return lo
def cut(ch,y0,y1):
    out=[]
    for p in ch:
        if p[3][1]<=y0+.01 or p[0][1]>=y1-.01: continue
        if p[0][1]<y0: p=split(p,at(p,y0))[1]
        if p[3][1]>y1: p=split(p,at(p,y1))[0]
        out.append(p)
    return out
n=lambda v:f'{v:.1f}'.rstrip('0').rstrip('.')
P=lambda q:f'{n(q[0])} {n(q[1])}'
def band(L,R,y0,y1,top=None):
    """closed path between the chains from y0 to y1; top = quadratic control point if the upper edge is curved"""
    l,r=cut(L,y0,y1),cut(R,y0,y1)
    d='M'+P(l[0][0])+(f'Q{P(top)} {P(r[0][0])}' if top else 'L'+P(r[0][0]))
    for p in r: d+='C'+' '.join(map(P,p[1:]))
    d+='L'+P(l[-1][3])
    for p in reversed(l): d+='C'+' '.join(map(P,(p[2],p[1],p[0])))
    return d+'z'
