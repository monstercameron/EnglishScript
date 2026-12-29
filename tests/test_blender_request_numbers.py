"""A request asked again inside a "Try:" gets the answer it had, and never the answer to another strand's request or to
another press on the page."""

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from englishscript._location_build import build_places
from englishscript.compiler import compile_source

TWO_RETRIES = ("""\
A tally has a count (number).
A tally lives on the server.
There is a tally called Log whose count is 0.
To record a given (number) with a gap (time):
  Let the copy be 0.
  On the customer device:
    Try up to 2 times:
      On the server:
        Add the given to Log's count.
        Set the copy to the given.
      Say "{the given} got {the copy}".
      Wait for the gap.
      Fail because "again".
    If that fails because of a network outage:
      Say "lost".
    If that fails:
      Say "{the given} failed".
Meanwhile:
  Record 100 with 2 seconds.
Record 1 with 3 seconds.
Say Log's count.
""", """\
1 got 1
100 got 100
100 got 100
1 got 1
100 failed
1 failed
101
""")
STRANDS_ASKED_AGAIN = ("""\
A tally has a count (number).
A tally lives on the server.
There is a tally called Log whose count is 0.
To go:
  On the customer device:
    Try up to 2 times:
      At the same time:
        On the server:
          Add 100 to Log's count.
        On the server:
          Add 1 to Log's count.
      Fail because "again".
    If that fails because of a network outage:
      Say "lost".
    If that fails:
      Say "failed".
Go.
Say Log's count.
""", """\
failed
101
""")
FAILING = """\
Use the page library.
A tally has a count (number).
A tally lives on the server.
There is a tally called Log whose count is 0.
There is a button called Left whose label is "Left".
There is a button called Right whose label is "Right".
There is a heading called Shown whose wording is "start".
To record a given (number):
  Let the copy be 0.
  On the customer device:
    Try up to 2 times:
      On the server:
        Add the given to Log's count.
        Set the copy to the given.
      Set Shown's wording to "{Shown's wording}, {the given} got {the copy}".
      Fail because "again".
    If that fails because of a network outage:
      Set Shown's wording to "lost".
    If that fails:
      Set Shown's wording to "{Shown's wording}, {the given} failed with {the copy}".
Whenever Left is pressed:
  Record 100.
Whenever Right is pressed:
  Record 1.
"""
TWO_CROSSINGS = """\
Use the page library.
A tally has a count (number).
A tally lives on the server.
There is a tally called Log whose count is 0.
There is a button called Left whose label is "Left".
There is a button called Right whose label is "Right".
There is a heading called Shown whose wording is "start".
To record a given (number):
  Let the copy be 0.
  On the customer device:
    Try up to 2 times:
      On the server:
        Add the given to Log's count.
        Set the copy to the given.
      On the server:
        Set the copy to Log's count.
      Set Shown's wording to "{the copy}".
    If that fails because of a network outage:
      Set Shown's wording to "lost".
    If that fails:
      Set Shown's wording to "{Shown's wording}, {the given} failed with {the copy}".
Whenever Left is pressed:
  Record 100.
Whenever Right is pressed:
  Record 1.
"""
BROWSER = r"""
class Node_ { constructor(t){this.tagName=t;this.children=[];this.childNodes=this.children;this.listeners={};this.attrs={};this.style={};this.dataset={};this.value="";
  this.classList={add(){},remove(){},toggle(){},contains(){return false}};}
  addEventListener(n,f){(this.listeners[n]=this.listeners[n]||[]).push(f);} setAttribute(k,v){this.attrs[k]=v;} removeAttribute(k){delete this.attrs[k];} getAttribute(k){return this.attrs[k];} hasAttribute(k){return k in this.attrs;}
  appendChild(c){this.children.push(c);c.parentNode=this;return c;} insertBefore(c){return this.appendChild(c);} removeChild(c){this.children.splice(this.children.indexOf(c),1);} remove(){} replaceChildren(...c){this.children=c;} querySelector(){return null} querySelectorAll(){return []} append(...c){c.forEach(x=>this.appendChild(x))} contains(){return true} focus(){}
  get firstChild(){return this.children[0]||null} get lastChild(){return this.children[this.children.length-1]||null} }
globalThis.document={createElement:t=>new Node_(t),createTextNode:t=>new Node_("#"+t),getElementById:()=>null,documentElement:new Node_("html"),body:new Node_("body"),activeElement:null,createDocumentFragment:()=>new Node_("f"),createElementNS:(n,t)=>new Node_(t),addEventListener(){},title:""};
globalThis.crypto={getRandomValues:a=>a.fill(7)};
globalThis.__PLACE_PEERS__={server:"http://x"};
let log=0; const store={}, seen=[]; const lag=n=>n?Promise.resolve().then(()=>lag(n-1)):Promise.resolve();
globalThis.fetch=async(url,o)=>{const b=JSON.parse(o.body),k=b.idempotency_key; const i=b.inputs; await lag(url.endsWith("1")?(i.given===100?40:90):30);
 if(!(k in store)){ if("given" in i){log+=i.given;store[k]={copy:i.given};} else store[k]={copy:log}; }
 seen.push(k); await lag(20); return {ok:true,json:async()=>({ok:true,outputs:store[k]})};};
"""
PRESSES = r"""
const out=[]; 
const root=new Node_("div"); const w=boot(root); const say=w.say.bind(w); w.say=t=>{out.push(""+t);say(t)};
const all=[]; const walk=n=>{all.push(n);n.children.forEach(walk)}; walk(root); for(const n of w.domNodes.values()) walk(n);
const buttons=[...new Set(all)].filter(n=>n.tagName==="button");
const press=b=>b.listeners.click.forEach(f=>f());
press(buttons[0]); press(buttons[1]);
lag(4000).then(()=>console.log(JSON.stringify({shown:[...w.things.values()].filter(t=>t.name==="Shown").map(t=>t.fields.wording),log})));
"""


def pressed(source):
    script = build_places(source).files["customer_device/web/app.js"]
    script = script.decode("utf-8") if isinstance(script, bytes) else script
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "page.js"
        path.write_text(BROWSER + re.sub(r"(?m)^export ", "", script) + PRESSES, encoding="utf-8")
        ran = subprocess.run(["osascript", "-l", "JavaScript", str(path)], capture_output=True, text=True, timeout=60)
    return json.loads(next(line for line in ran.stderr.splitlines() if line.startswith("{")))


class RequestNumbers(unittest.TestCase):
    def test_programs(self):
        for source, expected in (TWO_RETRIES, STRANDS_ASKED_AGAIN):
            said = []
            compile_source(source).run(out=said.append, simulated=True)
            self.assertEqual(said, expected.splitlines())

    @unittest.skipUnless(shutil.which("osascript"), "no JavaScript engine")
    def test_two_quick_presses_are_carried_out_one_after_the_other(self):
        self.assertEqual(pressed(FAILING), {"shown": ["start, 100 failed with 0, 1 failed with 0"], "log": 101})

    @unittest.skipUnless(shutil.which("osascript"), "no JavaScript engine")
    def test_a_page_may_cross_twice_in_one_block(self):
        self.assertEqual(pressed(TWO_CROSSINGS), {"shown": ["101"], "log": 101})


if __name__ == "__main__":
    unittest.main()
