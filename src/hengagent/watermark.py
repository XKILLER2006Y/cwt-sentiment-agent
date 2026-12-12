"""Author watermark: four independent layers plus a self-healing guard.

Layers, cheapest to remove first:

1. Credit line in the header, footer, <title>, <meta name="author"> and
   <html data-author> — the copy a reader is meant to see.
2. Three fixed, rotated CSS watermarks inside #wmg, offset from each other,
   so deleting "the watermark div" leaves two behind.
3. An SVG layer of tiled vector <text>. It is not a text node, so select-all
   and strip-text edits miss it, and CSS text-suppression rules do not apply.
4. A guard script that rebuilds layers 2 and 3 from an embedded base64 payload
   whenever they are removed or hidden, re-asserts their inline styles, and
   marks the page "MODIFIED COPY" if it cannot.

Limit, stated plainly: anyone who regenerates the report from this source can
change the mark. The layers stop the casual remove-the-div edit, not a rewrite
of the generator.
"""

from __future__ import annotations

import base64

from . import AUTHOR_EMAIL, AUTHOR_NAME

MARK = f"{AUTHOR_NAME} · {AUTHOR_EMAIL}"

_CSS = """
#wmg,#wmg *{box-sizing:border-box}
#wmg{position:fixed;inset:0;overflow:hidden;pointer-events:none;user-select:none;
 -webkit-user-select:none;z-index:0;contain:strict}
.wm{position:absolute;white-space:nowrap;font:800 clamp(26px,4.4vw,58px)/1 -apple-system,
 BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;letter-spacing:.06em;
 color:rgba(15,23,42,.055);pointer-events:none;user-select:none;-webkit-user-select:none}
.wm.a{top:50%;left:50%;transform:translate(-50%,-50%) rotate(-27deg)}
.wm.b{top:18%;left:6%;transform:rotate(-27deg)}
.wm.c{bottom:14%;right:4%;transform:rotate(-27deg)}
.wm.d{top:74%;left:2%;transform:rotate(-27deg);font-size:clamp(18px,2.6vw,32px)}
.wmv{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}
.wmv text{fill:#0f172a;fill-opacity:.028;font:700 30px -apple-system,"Segoe UI",Roboto,
 Helvetica,Arial,sans-serif;letter-spacing:4px}
#wmbanner{display:none;position:fixed;left:0;right:0;bottom:0;z-index:9999;background:#991b1b;
 color:#fff;font:600 13px/1.4 -apple-system,"Segoe UI",Roboto,Arial,sans-serif;padding:10px 16px;
 text-align:center;letter-spacing:.02em}
@media print{
  #wmg{position:fixed}
  .wm{color:rgba(15,23,42,.07)}
  .wmv text{fill-opacity:.04}
  #wmbanner{display:none!important}
}
"""


def _layers() -> str:
    return (
        f'<div class="wm a">{MARK}</div>'
        f'<div class="wm b">{MARK}</div>'
        f'<div class="wm c">{MARK}</div>'
        f'<div class="wm d">{MARK} — do not redistribute without attribution</div>'
        '<svg class="wmv" viewBox="0 0 1200 800" preserveAspectRatio="none" aria-hidden="true">'
        + "".join(
            f'<text x="{x}" y="{y}" transform="rotate(-27 {x} {y})">{MARK}</text>'
            for row, y in enumerate(range(90, 800, 118))
            for x in (-40, 420, 880)
        )
        + "</svg>"
    )


def _payload() -> str:
    """Layers 2 and 3 as base64, so the rebuild source is one opaque token."""
    return base64.b64encode(_layers().encode("utf-8")).decode("ascii")


_GUARD = """
(function(){
  var P="%PAYLOAD%",busy=false,root=null;
  function unpack(s){
    var bin=atob(s),n=bin.length,b=new Uint8Array(n),i;
    for(i=0;i<n;i++)b[i]=bin.charCodeAt(i);
    return new TextDecoder().decode(b);
  }
  function banner(on){
    var b=document.getElementById("wmbanner");
    if(!b){b=document.createElement("div");b.id="wmbanner";
      b.textContent="MODIFIED COPY — original attribution (Samar Rai · samarrai2612@gmail.com) was removed from this file.";
      (document.body||document.documentElement).appendChild(b);}
    b.style.display=on?"block":"none";
  }
  function looksIntact(el){
    if(!el||!el.isConnected)return false;
    var cs=getComputedStyle(el);
    if(cs.display==="none"||cs.visibility==="hidden"||parseFloat(cs.opacity)===0)return false;
    if(el.getAttribute("data-src")!==P)return false;
    if(el.querySelectorAll(".wm").length<4)return false;
    if(!el.querySelector(".wmv text"))return false;
    return true;
  }
  function build(src){
    var el=document.createElement("div");
    el.id="wmg";el.setAttribute("aria-hidden","true");el.setAttribute("data-src",P);
    el.innerHTML=src;
    el.style.cssText="position:fixed;inset:0;overflow:hidden;pointer-events:none;z-index:0";
    if(document.body&&document.body.firstChild)document.body.insertBefore(el,document.body.firstChild);
    else (document.body||document.documentElement).appendChild(el);
    return el;
  }
  function heal(){
    if(busy)return;busy=true;
    try{
      if(!looksIntact(root)){
        var bad=document.getElementById("wmg");
        if(bad){bad.remove();bad=null;}
        try{root=build(unpack(P));banner(false);}
        catch(e){banner(true);}
      }
    }catch(e){banner(true);}
    busy=false;
  }
  root=document.getElementById("wmg");
  addEventListener("DOMContentLoaded",heal);
  addEventListener("load",heal);
  addEventListener("beforeprint",heal);
  try{
    new MutationObserver(heal).observe(document.documentElement,
      {childList:true,subtree:true,attributes:true,attributeFilter:["style","class","hidden"]});
  }catch(e){}
  setInterval(heal,900);
})();
"""


def css() -> str:
    return _CSS


def markup() -> str:
    """Style block, #wmg layer container and the guard. Empty when no author."""
    return (
        f"<style>{_CSS}</style>\n"
        f'<div id="wmg" aria-hidden="true" data-src="{_payload()}">{_layers()}</div>\n'
        f'<script>{_GUARD.replace("%PAYLOAD%", _payload())}</script>\n'
    )


def verify(markup_text: str) -> dict:
    """Structural check used by `run.py verify`. Returns facts, not a verdict."""
    facts = {
        "author_meta": f'name="author" content="{AUTHOR_NAME}' in markup_text,
        "title_mark": MARK in markup_text,
        "wm_nodes": markup_text.count('class="wm '),
        "svg_text": markup_text.count("<text x="),
        "guard": "MutationObserver" in markup_text and "setInterval" in markup_text,
        "payload": _payload() in markup_text,
    }
    facts["intact"] = (
        facts["author_meta"]
        and facts["title_mark"]
        and facts["wm_nodes"] >= 4
        and facts["svg_text"] >= 12
        and facts["guard"]
        and facts["payload"]
    )
    return facts
