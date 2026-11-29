"""Build index.html: one self-contained page that shows the deck in a browser (arrow keys, or click the left/right edge).
Run: python3 build_index.py   (re-run after editing deck.css or any slide)"""
import json, re
from pathlib import Path

here = Path(__file__).resolve().parent
deck = json.loads((here / "deck.json").read_text())
css = (here / "deck.css").read_text()
slides = [(here / "slides" / f"{i}.html").read_text() for i in deck["order"]]
fonts = "".join(f'<link rel="stylesheet" href="{f["href"]}">' for f in deck["faces"].values())

viewer_css = """
html,body{margin:0;height:100%;background:#05080F;overflow:hidden}
#stage{position:absolute;left:0;top:0;width:1920px;height:1080px;transform-origin:0 0}
#stage section{box-sizing:border-box;width:1920px;height:1080px;position:absolute;left:0;top:0;overflow:hidden;display:none}
#stage section.on{display:block}
#stage section aside{display:none}
#stage ul,#stage ol{margin:0;padding-left:1.1em}
x-shape,x-icon{display:block}
x-shape[kind=arrow-right]{clip-path:polygon(0 30%,60% 30%,60% 0,100% 50%,60% 100%,60% 70%,0 70%)}
x-icon::before{display:block;font-size:56px;line-height:1}
x-icon[name=Warning]::before{content:"\\26A0"}
x-icon[name=Users]::before{content:"\\1F465"}
x-icon[name=Lock]::before{content:"\\1F512"}
x-icon[name=Chat]::before{content:"\\1F4AC"}
x-icon[name=Lightbulb]::before{content:"\\1F4A1"}
x-icon[name=Link]::before{content:"\\1F517"}
x-icon[name=Verified]::before{content:"\\2705"}
x-icon[name=CheckCircle]::before{content:"\\2705"}
x-icon[name=Activity]::before{content:"\\1F4CA"}
#hud{position:fixed;right:18px;bottom:12px;color:#7C8FAA;font:14px 'Source Sans 3',Arial,sans-serif;z-index:9}
.nav{position:fixed;top:0;bottom:0;width:12%;z-index:8;cursor:pointer}
#prev{left:0}#next{right:0}
"""

js = """
const S=[...document.querySelectorAll('#stage section')],st=document.getElementById('stage'),hud=document.getElementById('hud');
let i=Math.max(0,Math.min(S.length-1,(parseInt(location.hash.slice(1))||1)-1));
function fit(){const k=Math.min(innerWidth/1920,innerHeight/1080);st.style.transform=`scale(${k})`;st.style.left=(innerWidth-1920*k)/2+'px';st.style.top=(innerHeight-1080*k)/2+'px'}
function show(n){i=Math.max(0,Math.min(S.length-1,n));S.forEach((s,j)=>{s.classList.remove('on');if(j===i){void s.offsetWidth;s.classList.add('on')}});hud.textContent=(i+1)+' / '+S.length;history.replaceState(null,'','#'+(i+1))}
addEventListener('resize',fit);
addEventListener('keydown',e=>{if(['ArrowRight','PageDown',' ','Enter'].includes(e.key))show(i+1);if(['ArrowLeft','PageUp','Backspace'].includes(e.key))show(i-1);if(e.key==='Home')show(0);if(e.key==='End')show(S.length-1)});
document.getElementById('next').onclick=()=>show(i+1);document.getElementById('prev').onclick=()=>show(i-1);
fit();show(i);
"""

html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{deck['title']}</title>{fonts}
<style>{css}{viewer_css}</style></head>
<body><div id="stage">{''.join(slides)}</div>
<div class="nav" id="prev"></div><div class="nav" id="next"></div><div id="hud"></div>
<script>{js}</script></body></html>
"""
(here / "index.html").write_text(html, encoding="utf-8")
print(f"wrote index.html: {len(slides)} slides")
