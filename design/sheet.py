import os,re
B=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def S(p,style='',cls='',label='Fazan icon'):
    s=re.sub(r'<title>.*?</title>','',open(f'{B}/{p}').read().strip())
    return s.replace('<svg ',f'<svg role="img" aria-label="{label}" class="{cls}" style="{style}" ',1)
def px(p,z,rad='20%'): return S(p,f'width:{z}px;height:{z}px;border-radius:{rad}')
I='assets/icon.svg'
def strip(cls,mono): return f'<div class="sw {cls}"><div class="row">{px(I,80)}{px(I,64,"50%")}{px(I,32)}{px(I,24)}{px("assets/icon-16.svg",16,"15%")}</div><div class="row mono">{px(mono,64,"0")}{px(mono,32,"0")}</div></div>'
c=dict(Blotter='#F2B6BC',Neck='#12382F',Balduque='#D92B2B',Lit='#E8423E',Stamp='#CF7484',Rump='#9DB5AA',Slip='#FCF5F5')
pal=[('Blotter','Pink blotting paper. Text on dark.'),('Neck','Green-black of the neck. Ground of the icon; text on light.'),('Balduque','The red ribbon that ties Spanish case files. The face and the margin line; warnings and changed text. On light only.'),('Lit','Balduque, lighter. The same parts on dark; not for small text.'),('Slip','Pale paper. The bird and the lines on dark; light page surface.'),('Stamp','Worn rubber-stamp ink. Lines and rules; warnings on dark.'),('Rump','Grey-green of the lower back. Second text on dark, borders.')]
PAL=''.join(f'<div class="p"><div class="chip" style="background:{c[k]}"></div><div><b>{k}</b> <code>{c[k]}</code><br><span>{t}</span></div></div>' for k,t in pal)
rej=[('three-lines','Three lines','The old logo. The line under the name did not read as a tail.'),('duck','The duck','The body was a boat floating on a line.'),('standing','Standing bird','Upright and with legs, but the head is too small at 24 px and it reads as a gull or a roadrunner.'),('ring-text','Text on the ring','A good portrait. The writing on the ring is lost at 32 px, and there is no tail for the logo.'),('section-sign','Section sign','Reads as a swan or a snake first.'),('portrait','Plain portrait','The clearest bird, but nothing in it is about text.')]
REJ=''.join(f'<figure>{S(f"design/rejected/{k}.svg","border-radius:18%","big",t)}<div class="sizes">{px(f"design/rejected/{k}.svg",32)}{px(f"design/rejected/{k}.svg",24)}</div><figcaption><b>{t}</b><br>{x}</figcaption></figure>' for k,t,x in rej)
def gh(cls,logo): return f'''<div class="sw gh {cls}"><div class="bar">{px(I,24,"50%")}<span>owner / <b>fazan</b></span><span class="pub">Public</span></div><div class="tabs"><span class="on">Code</span><span>Issues</span><span>Pull requests</span></div><div class="readme"><div class="fn">README</div>{S(logo,"width:min(300px,100%)","","Fazan logo")}</div></div>'''
open(B+'/design/sheet.html','w').write(f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Fazan: logo, icon and colours</title>
<style>
html,body{{margin:0;padding:0}}
body{{font:14px/1.5 system-ui,sans-serif;color:var(--foreground,CanvasText)}}
h2{{font-size:17px;font-weight:600;margin:36px 0 6px}} h2:first-of-type{{margin-top:0}}
p{{margin:0 0 14px;max-width:62ch}} figure{{margin:0;min-width:0}} svg{{display:block;flex:none}}
figcaption,.p span,.note{{color:var(--muted-foreground,GrayText)}} figcaption b{{color:var(--foreground,CanvasText)}}
.big{{width:100%;height:auto}} .sizes{{display:flex;align-items:end;gap:8px;margin:8px 0}} figcaption{{font-size:12px;line-height:1.45}}
.rej{{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:16px}}
.two{{display:grid;grid-template-columns:1fr 1fr;gap:12px}}
.sw{{padding:24px;border-radius:8px;min-width:0;box-sizing:border-box}}
.light{{background:#fff;color:#1f2328;box-shadow:inset 0 0 0 1px #d1d9e0}} .dark{{background:#0d1117;color:#f0f6fc;box-shadow:inset 0 0 0 1px #3d444d}}
.row{{display:flex;align-items:center;gap:14px}} .mono{{margin-top:18px}}
.pal{{display:grid;grid-template-columns:1fr 1fr;gap:14px 24px;margin:10px 0 16px}} .p{{display:flex;gap:12px;font-size:13px}} .chip{{width:56px;height:56px;border-radius:6px;flex:none;box-shadow:inset 0 0 0 1px #8885}}
code{{font:12px ui-monospace,monospace}}
.gh{{padding:14px 16px;font-size:14px}} .bar{{display:flex;align-items:center;gap:8px}} .pub{{font-size:12px;border:1px solid #8888;border-radius:99px;padding:0 7px}}
.tabs{{display:flex;gap:16px;margin:12px -16px 14px;padding:0 16px;border-bottom:1px solid #8886;font-size:13px;white-space:nowrap}} .tabs span{{padding-bottom:7px}} .on{{box-shadow:inset 0 -2px #fd8c73}}
.readme{{border:1px solid #8886;border-radius:6px;padding:12px 14px}} .readme p{{margin:12px 0 2px}} .fn{{font-size:12px;margin-bottom:12px}}
@media(max-width:560px){{.two,.pal{{grid-template-columns:1fr}} .sw{{padding:18px}} .gh{{padding:14px 16px}}
.rej{{grid-template-columns:1fr}} .rej figure{{display:grid;grid-template-columns:72px 1fr;column-gap:12px}} .rej .sizes{{display:none}}}}
</style></head><body>
<h2>Logo</h2>
<div class="sw light">{S("assets/logo.svg","width:100%;height:auto","","Fazan logo on light")}</div><div class="sw dark" style="margin-top:12px">{S("assets/logo-dark.svg","width:100%;height:auto","","Fazan logo on dark")}</div>
<p style="margin-top:14px">A pheasant in a passport photo, on a legal pad. The beak leaves the photo, crosses the red margin line and points at the text. The red face is a quotation mark. The letters are Besley Bold (SIL Open Font License), as outlines.</p>
<h2>Icon</h2><div class="two">{strip("light","assets/icon-mono-light.svg")}{strip("dark","assets/icon-mono-dark.svg")}</div><p class="note" style="margin-top:8px">80 px, 64 px in a circle, 32, 24 and 16 px. The 16 px one is a separate drawing. Below: one colour.</p>
<h2>On GitHub</h2><p class="note">A mock. The avatar beside the name is 24 px.</p><div class="two">{gh("light","assets/logo.svg")}{gh("dark","assets/logo-dark.svg")}</div>
<h2>Colours</h2><div class="pal">{PAL}</div>
<p class="note">Two weak pairs, for large text and lines only: Stamp on Slip (3.0) and Stamp on Neck (3.9). Balduque is not for text on dark.</p>
<h2>Rejected</h2><div class="rej" style="margin-top:10px">{REJ}</div>
</body></html>''')
