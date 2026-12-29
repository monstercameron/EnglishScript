"""The page library: things that are elements of a web page.

A program that says "Use the page library." gets the kinds of thing in KINDS.
Each thing of one of those kinds *is* an element of the page. The oldest are:

    panel     a box that holds other elements, side by side where they fit
    heading   a title
    note      a line of text
    field     a box to type in
    button    something to press
    card      a line with a tick box, words that can be edited where they
              stand, a tag, a star and a cross to dismiss it
    gauge     a bar that shows how far along something is
    picture   an image, with words for a reader who cannot see it
    link      words that lead somewhere else
    table     rows of cells: a "row" belongs to a table, a "cell" to a row
    menu      a list to choose one of: an "option" belongs to a menu
    code      lines of program text, its quoted texts, numbers and keywords
              picked out

The binding goes both ways and there is nothing else to call.

  * What the program changes, the page shows. Setting a note's wording changes
    the words on the page; "Now the card is hidden." takes it off the page;
    removing a thing removes its element; making a thing makes one.
  * What a person does, the program sees. Typing changes the field's wording,
    a tick box changes whether its card is ticked, and a press makes a button
    "pressed". The program answers with "Whenever":

        Whenever Adder becomes pressed:
          There is a new card whose wording is Entry's wording.

Five adjectives are momentary: a button is "pressed", a field is "changed"
(something was typed in it) or "entered" (Enter was pressed in it), and a card
is "reworded" (its words were edited) or "dismissed" (its cross was pressed)
only while the program's answer to that is being carried out.

Elements are laid out in the order their things were made. An element whose
panel is given sits inside that panel, again in the order made. A card may be
given an order, a number: cards with a lower order come first, and cards with
the same order (or none, which counts as 0) stay in the order made.

Outside a browser there is no page, so the library keeps a stand-in for one in
memory, and sketches it in text when the program ends. The functions at the
end of this module press, type and tick on that stand-in, which is how the
tests use a page without a browser.

In a browser (Pyodide), the page is built inside the element whose id is
"englishscript-page", or at the end of the document if there is none. What is
"remembered" is kept in the browser's local storage, so it is still there the
next time the page is opened.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
import itertools
import json
import functools
import math
import re
import weakref
from fractions import Fraction

from ..lexer import EnglishError
from ..runtime import NumberTooLong
from .. import _sandbox
from .. import _form_validation
from .. import _accessibility
from . import _web_style as web_style

SHADES = (("lightest", "#ffffff"), ("light", "#aaaaaa"), ("dark", "#555555"), ("darkest", "#000000"))
ROUTE = (("field", "router", "path", None), ("mark", "router", "changed", None))
CHANGES = {
    **dict.fromkeys(("fill", "paint", "trace", "shade", "move the pen", "draw the row", "remember", "forget",
                     "title the page", "describe the page", "load fonts", "download"), ()),
    "go": ROUTE,
    "go back": ROUTE,
}

SOURCE = '''
A panel has a title (text, if any), a look (text, if any), an anchor (text, if any), a pointer x (number), a pointer y (number), and a panel (panel, if any).
A panel starts with a pointer x of 0 and a pointer y of 0.
A panel can be hidden.
A panel can be omitted.
A panel can be pressed.

A confidential panel is a kind of panel.

A header is a kind of panel.
A navigation is a kind of panel.
A sidebar is a kind of panel.
An article is a kind of panel.
A footer is a kind of panel.

A dialog is a kind of panel.
A dialog can be opened.
A dialog can be dismissed.

An expander is a kind of panel.
An expander also has a summary (text).
An expander starts with a summary of "".
An expander can be opened.

A heading has a wording (text), a level (number), a look (text, if any), an anchor (text, if any), and a panel (panel, if any).
A heading starts with a wording of "" and a level of 1.
A heading can be hidden.
A heading's level is always divisible by 1.
A heading's level is never less than 1.
A heading's level is never more than 6.

A paragraph has a wording (text), a look (text, if any), and a panel (panel, if any).
A paragraph starts with a wording of "".
A paragraph can be hidden.

A quote has a wording (text), a look (text, if any), and a panel (panel, if any).
A quote starts with a wording of "".
A quote can be hidden.

A prose has a wording (text), a look (text, if any), and a panel (panel, if any).
A prose starts with a wording of "".
A prose can be hidden.

A badge has a wording (text), a look (text, if any), and a panel (panel, if any).
A badge starts with a wording of "".
A badge can be hidden.

A divider has a look (text, if any) and a panel (panel, if any).
A divider can be hidden.

A note has a wording (text), a look (text, if any), and a panel (panel, if any).
A note starts with a wording of "".
A note can be hidden.
A note can be quiet.

A format is one of plain, password, email, search, numeric, date or url.

A field has a wording (text), a hint (text, if any), a label (text, if any), a format (format), a look (text, if any), and a panel (panel, if any).
A field starts with a wording of "" and a format of plain.
A field can be entered.
A field can be changed.
A field can be disabled.
A field can be invalid.
A field is valid when the field's value is not nothing.
A field can be hidden.

An editor has a wording (text), a hint (text, if any), a label (text, if any), a line count (number), a look (text, if any), and a panel (panel, if any).
An editor starts with a wording of "" and a line count of 4.
An editor can be changed.
An editor can be disabled.
An editor can be invalid.
An editor is valid when the editor's value is not nothing.
An editor can be hidden.

A button has a label (text), a look (text, if any), and a panel (panel, if any).
A button can be pressed.
A button can be chosen.
A button can be disabled.
A button can be hidden.

A dialog has an opener (button, if any).

A toggle has a label (text), a look (text, if any), and a panel (panel, if any).
A toggle can be checked.
A toggle can be disabled.
A toggle can be changed.
A toggle can be hidden.

A checkbox has a label (text), a look (text, if any), and a panel (panel, if any).
A checkbox can be checked.
A checkbox can be disabled.
A checkbox can be changed.
A checkbox can be hidden.

A slider has a label (text, if any), a level (number), a minimum (number), a maximum (number), a step (number), a look (text, if any), and a panel (panel, if any).
A slider starts with a level of 0, a minimum of 0, a maximum of 100, and a step of 1.
A slider can be disabled.
A slider can be changed.
A slider can be hidden.

A card has a wording (text), a tag (text, if any), an order (number, if any), a look (text, if any), and a panel (panel, if any).
A card can be ticked.
A card can be starred.
A card can be reworded.
A card can be dismissed.
A card can be hidden.

A gauge has a level (number), a limit (number), a look (text, if any), and a panel (panel, if any).
A gauge starts with a level of 0 and a limit of 1.
A gauge can be hidden.

A shade is one of white, light gray, dark gray or black.

A canvas has a width (number), a height (number), a caption (text, if any), a look (text, if any), a pointer x (number), a pointer y (number), and a panel (panel, if any).
A canvas starts with a pointer x of 0 and a pointer y of 0.
A canvas can be hidden.
A canvas can be pressed.
A canvas's width is always divisible by 1.
A canvas's height is always divisible by 1.
A canvas's width is never less than 1.
A canvas's width is never more than 1024.
A canvas's height is never less than 1.
A canvas's height is never more than 1024.

A picture has a source (text), a caption (text, if any), a look (text, if any), and a panel (panel, if any).
A picture can be hidden.
A picture can be decorative.

A link has a wording (text), a target (text), a look (text, if any), and a panel (panel, if any).
A link can be outbound.
A link can be chosen.
A link can be hidden.

A table has a title (text, if any), a look (text, if any), and a panel (panel, if any).
A table can be hidden.
A row has a table (table), some words (list of text), and a look (text, if any).
A row can be leading.
A row can be pressed.
A row can be hidden.
A cell has a wording (text), a row (row), and a look (text, if any).

A menu has a hint (text, if any), a label (text, if any), a look (text, if any), and a panel (panel, if any).
A menu can be disabled.
A menu can be hidden.
An option has a wording (text), a menu (menu), and a look (text, if any).
An option can be picked.

A code has a wording (text), some keywords (list of text), a first line (number, if any), a caption (text, if any), a look (text, if any), and a panel (panel, if any).
A code starts with a wording of "".
A code can be hidden.

A keyboard has some keys (list of text), some typing keys (list of text), a key (text) and a held (text).
A keyboard starts with a key of "" and a held of "".
A keyboard can be pressed.
A keyboard can be released.

A router has a path (text).
A router starts with a path of "/".
A router can be changed.

A theme is one of system, light or dark.

To fill a canvas (canvas) from a left (number) by a top (number) with a width (number) over a height (number) as a shade (shade) is done by the library.
To paint a canvas (canvas) at a column (number) by a down (number) with a shade (shade) is done by the library.
To trace a canvas (canvas) from a start column (number) by a start row (number) to a finish column (number) at a finish row (number) with a shade (shade) is done by the library.
To shade a canvas (canvas) at a column (number) by a down (number) with a vertices (list of numbers) as a shade (shade) is done by the library.
To move the pen to a left (number) by a top (number) is done by the library.
To draw the row a pixels (text) on a canvas (canvas) at a left (number) by a top (number) is done by the library.
To work out the pixel (number) of a canvas (canvas) at a column (number) by a down (number) is done by the library.

To remember a line (text) under a key (text) is done by the library.
To forget a key (text) is done by the library.
To work out the memory (text, if any) of a key (text) is done by the library.

To title the page a wording (text) is done by the library.
To describe the page as a wording (text) is done by the library.
To load fonts from a source (text) is done by the library.
To go to a path (text) is done by the library.
To go back is done by the library.
To download a content (text) as a filename (text) is done by the library.
To mount a source (text) into a target (panel) is done by the library.
To clear the mount on a target (panel) is done by the library.
To work out the current route (text) is done by the library.
To work out the current theme (theme) is done by the library.

A heading can be omitted.
A paragraph can be omitted.
A quote can be omitted.
A prose can be omitted.
A badge can be omitted.
A divider can be omitted.
A note can be omitted.
A field can be omitted.
An editor can be omitted.
A button can be omitted.
A toggle can be omitted.
A checkbox can be omitted.
A slider can be omitted.
A card can be omitted.
A gauge can be omitted.
A picture can be omitted.
A link can be omitted.
A table can be omitted.
A row can be omitted.
A cell can be omitted.
A menu can be omitted.
An option can be omitted.
A canvas can be omitted.
A code can be omitted.
A keyboard can be omitted.
A router can be omitted.
'''

NAME = "page"
NUMERIC_CHOICES = {"shade"}
LANDMARK_TAGS = {
    "header": "header",
    "navigation": "nav",
    "sidebar": "aside",
    "article": "article",
    "footer": "footer",
}
KINDS = (
    "panel", "header", "navigation", "sidebar", "article", "footer", "dialog", "expander",
    "heading", "paragraph", "quote", "prose", "badge", "divider", "note", "field", "editor", "button",
    "toggle", "checkbox", "slider", "card", "gauge", "picture", "link",
    "table", "row", "cell", "menu", "option", "canvas", "code", "keyboard", "router",
)
VISUAL_KINDS = tuple(k for k in KINDS if k not in ("keyboard", "router"))
INSIDE = {"row": "table", "cell": "row", "option": "menu"}
HOLDERS = {
    "panel": "body",
    "header": None,
    "navigation": None,
    "sidebar": None,
    "article": None,
    "footer": None,
    "dialog": None,
    "expander": "body",
    "table": "body",
    "row": None,
    "menu": None,
}
MOMENTARY = {
    "panel": ("pressed",),
    "header": ("pressed",),
    "navigation": ("pressed",),
    "sidebar": ("pressed",),
    "article": ("pressed",),
    "footer": ("pressed",),
    "dialog": ("pressed", "dismissed"),
    "expander": ("pressed",),
    "row": ("pressed",),
    "canvas": ("pressed",),
    "button": ("pressed",),
    "field": ("entered", "changed"),
    "editor": ("changed",),
    "toggle": ("changed",),
    "checkbox": ("changed",),
    "slider": ("changed",),
    "card": ("dismissed", "reworded"),
    "keyboard": ("pressed", "released"),
    "router": ("changed",),
}
MOUNT = "englishscript-page"
_MOUNT_STACK = []
_HEADLESS_DEPTH = 0
PREFIX = "englishscript:"
LEAVING = 260
ROOT = 0
STYLE_ELEMENT_ID = "es-app-style"


# --------------------------------------------------------------- a stand-in page


class Node:
    """An element of the stand-in page. It has the few members of a browser's
    element that this library uses, under the same names, so that one piece of
    code drives both."""

    #: Put a list here to have every write to an element noted in it, as
    #: (element, member, value). The tests use it to see what was written.
    LOG = None

    def __init__(self, tag):
        self.tag = tag
        self.attributes = {}
        self.children = []
        self.parent = None
        self.listeners = {}
        self.textContent = ""
        self.value = ""
        self.checked = False
        self.selected = False
        self.hidden = False
        self.disabled = False
        self.open = False
        self.className = ""
        self.styles = {}
        self.paper_doc = None

    def __setattr__(self, name, value):
        if Node.LOG is not None and name in ("textContent", "value", "checked", "selected", "hidden", "disabled", "open"):
            Node.LOG.append((self, name, value))
        object.__setattr__(self, name, value)

    def set_style(self, prop, value):
        if value is None or value == "":
            self.styles.pop(prop, None)
        else:
            self.styles[prop] = str(value)

    def focus(self):
        if self.paper_doc is not None:
            self.paper_doc.activeElement = self

    def scrollIntoView(self, *args, **kwargs):
        if self.paper_doc is not None:
            self.paper_doc.scrolled_to = self

    def showModal(self):
        self.open = True

    def close(self):
        self.open = False

    def setAttribute(self, name, value):
        if Node.LOG is not None:
            Node.LOG.append((self, name, str(value)))
        self.attributes[name] = str(value)

    def removeAttribute(self, name):
        self.attributes.pop(name, None)

    def appendChild(self, child):
        if child.parent is not None:
            child.parent.children.remove(child)
        child.parent = self
        self.children.append(child)
        return child

    def insertBefore(self, child, before):
        if child.parent is not None:
            child.parent.children.remove(child)
        child.parent = self
        self.children.insert(self.children.index(before), child)
        return child

    def removeChild(self, child):
        self.children.remove(child)
        child.parent = None
        return child

    def blur(self):
        self.fire("blur")

    def addEventListener(self, name, handler):
        self.listeners.setdefault(name, []).append(handler)

    def fire(self, name, **details):
        event = Happening(self, **details)
        for handler in list(self.listeners.get(name, ())):
            handler(event)

    def __repr__(self):
        return f"<{self.tag} {self.className}>"


class Happening:
    def __init__(self, target, **details):
        self.target = target
        self.key = details.get("key", "")
        self.ctrlKey = bool(details.get("ctrlKey", False))
        self.metaKey = bool(details.get("metaKey", False))
        self.altKey = bool(details.get("altKey", False))
        self.shiftKey = bool(details.get("shiftKey", False))
        if "clientX" in details:
            self.clientX = details["clientX"]
        if "clientY" in details:
            self.clientY = details["clientY"]

    def preventDefault(self):
        pass


class Paper:
    def __init__(self):
        self.root = Node("main")
        self.root.paper_doc = self
        self.kept = {}
        self.title = ""
        self.description = ""
        self.theme = "system"
        self.css = ""
        self.route = "/"
        self.history = ["/"]
        self.clipboard = ""
        self.downloads = []
        self.font_urls = []
        self.activeElement = None
        self.scrolled_to = None
        self.scrolled_top = False
        self.scrolled_anchor = None

    def createElement(self, tag):
        node = Node(tag)
        node.paper_doc = self
        return node


class Far(Node):
    paper = None
    MEMBERS = ("className", "textContent", "value", "checked", "selected", "hidden", "disabled", "open")

    def __setattr__(self, name, value):
        Node.__setattr__(self, name, value)
        if self.paper is not None and name in Far.MEMBERS:
            self.paper.note("set", self.id, name, value)

    def set_style(self, prop, value):
        Node.set_style(self, prop, value)
        if self.paper is not None:
            self.paper.note("style", self.id, prop, "" if value is None else str(value))

    def setAttribute(self, name, value):
        Node.setAttribute(self, name, value)
        self.paper.note("attr", self.id, name, str(value))

    def removeAttribute(self, name):
        Node.removeAttribute(self, name)
        self.paper.note("unattr", self.id, name)

    def appendChild(self, child):
        Node.appendChild(self, child)
        self.paper.note("put", self.id, child.id, None)
        return child

    def insertBefore(self, child, before):
        Node.insertBefore(self, child, before)
        self.paper.note("put", self.id, child.id, before.id)
        return child

    def removeChild(self, child):
        Node.removeChild(self, child)
        self.paper.note("remove", child.id)
        return child


class Remote:
    def __init__(self, send, memory):
        self.send = send
        self.memory = memory
        self.patches = []
        self.nodes = weakref.WeakValueDictionary()
        self.serials = itertools.count(ROOT + 1)
        self.root = Far("main")
        self.root.id = ROOT
        self.root.paper = self
        self.title = ""
        self.description = ""
        self.theme = "system"
        self.css = ""
        self.route = "/"
        self.history = ["/"]
        self.clipboard = ""
        self.downloads = []

    def createElement(self, tag):
        node = Far(tag)
        node.id = next(self.serials)
        node.paper = self
        self.nodes[node.id] = node
        self.note("make", node.id, tag)
        return node

    def note(self, *patch):
        self.patches.append(list(patch))

    def leave(self, parent, node):
        Node.removeChild(parent, node)
        self.note("leave", node.id)

    def frame(self, node, width, height, pixels):
        self.note("frame", node.id, width, height, base64.b64encode(pixels).decode("ascii"))

    def code(self, node, first, lines):
        self.note("code", node.id, first, lines)

    def keys(self, serial, keys, typing_keys):
        self.note("keys", serial, list(keys), list(typing_keys))

    def keep(self, key, line):
        self.memory[key] = line
        self.note("keep", key, line)

    def forget(self, key):
        self.memory.pop(key, None)
        self.note("forget", key)

    def holds(self, node):
        while node is not None and node is not self.root:
            node = node.parent
        return node is self.root

    def flush(self):
        if self.patches:
            patches, self.patches = self.patches, []
            self.send(json.dumps(patches, separators=(",", ":")))


STORE = {}
def use_remote_canvas(world, callback):
    if not callable(callback):
        raise TypeError("The canvas callback must be callable.")
    state = world.libraries[NAME]
    if "backend" in state or "remote_page" in state:
        raise RuntimeError("The page backend has already been selected for this world.")
    state["remote_canvas"] = callback


def use_remote_page(world, send, memory=None):
    if not callable(send):
        raise TypeError("The page's send must be callable.")
    state = world.libraries[NAME]
    if "backend" in state or "remote_canvas" in state:
        raise RuntimeError("The page backend has already been selected for this world.")
    state["remote_page"] = Remote(send, {} if memory is None else memory)


EVENTS = {
    "pressed": ("es-button", "click", None),
    "panel_pressed": ("es-clickable", "click", None),
    "typed": ("es-field", "input", "value"),
    "entered": ("es-field", "keydown", "value"),
    "edited": ("es-editor", "input", "value"),
    "checked": ("es-toggle-input", "change", "checked"),
    "box_checked": ("es-checkbox-input", "change", "checked"),
    "slid": ("es-slider-input", "input", "value"),
    "dialog_dismissed": ("es-dialog", "close", None),
    "expander_toggled": ("es-expander", "toggle", "open"),
    "ticked": ("es-card-box", "change", "checked"),
    "starred": ("es-card-star", "click", None),
    "reworded": ("es-card-words", "blur", "textContent"),
    "dismissed": ("es-card-cross", "click", None),
    "picked": ("es-menu", "change", "value"),
}


def remote_event(world, text):
    paper = _state(world)["backend"].remote_page
    if paper is None:
        raise RuntimeError("The remote page backend has not been selected for this world.")
    event = json.loads(text)
    kind = event.get("event")
    if kind == "route":
        navigate(world, str(event.get("value", "/")))
        sync(world)
        return
    if kind in ("keydown", "keyup", "keyblur"):
        serial = event.get("id")
        if kind == "keyblur":
            blur_keys(world)
        else:
            kb = next((t for t in world.things.get("keyboard", ()) if not t.removed and t.serial == serial), None)
            if kb is not None:
                if kind == "keydown":
                    press_key(world, kb, str(event.get("value", "")))
                else:
                    release_key(world, kb, str(event.get("value", "")))
        sync(world)
        return
    if kind not in EVENTS:
        raise ValueError(f"A page event cannot be {kind!r}.")
    css, name, member = EVENTS[kind]
    node = paper.nodes.get(event.get("id"))
    if node is not None and css in node.className.split() and paper.holds(node):
        if member is not None:
            value = event.get("value", "")
            object.__setattr__(node, member, bool(value) if member in ("checked", "open") else str(value))
        node.fire(name, key="Enter")
    sync(world)


# -------------------------------------------------------------- the two backends


class Backend:
    """Where the page is: a browser's document, or the stand-in."""

    def __init__(self, remote_canvas=None, remote_page=None, mount_node=None, headless=False):
        self.browser = False
        self.remote_canvas = remote_canvas
        self.remote_page = remote_page
        self.scoped = mount_node is not None
        self.memory = None
        self.route = "/"
        self.go_to = None
        self.proxies = []
        self.listeners = []
        self.told = None
        if self.remote_page is not None:
            self.document = remote_page
            self.root = self.document.root
            return
        if self.remote_canvas is not None or headless:
            self.document = Paper()
            if mount_node is not None and isinstance(mount_node, Node):
                for child in list(mount_node.children):
                    mount_node.removeChild(child)
                self.root = mount_node
            else:
                self.root = self.document.root
            return
        try:
            import js  # noqa: PLC0415 - only there under Pyodide
            from pyodide.ffi import create_proxy  # noqa: PLC0415
            document = js.document
            document.createElement  # a worker has "js" but no document
        except Exception:  # noqa: BLE001 - no browser: use the stand-in
            self.document = Paper()
            if mount_node is not None and isinstance(mount_node, Node):
                for child in list(mount_node.children):
                    mount_node.removeChild(child)
                self.root = mount_node
            else:
                self.root = self.document.root
            return
        self.browser = True
        self.js = js
        self.create_proxy = create_proxy
        self.document = document
        if mount_node is not None:
            mount_node.textContent = ""
            self.root = mount_node
            return
        root = document.getElementById(MOUNT)
        if root is None:
            root = document.createElement("main")
            root.setAttribute("id", MOUNT)
            document.body.appendChild(root)
        root.textContent = ""  # a page run again starts from nothing
        self.root = root

    def tell(self, message):
        """Say in front of the page why the last thing somebody did failed, or take that away again."""
        if self.told is not None:
            if self.browser:
                self.told.remove()
            self.told = None
        if message is None or self.scoped or self.remote_page is not None:
            return
        self.told = self.document.createElement("p")
        self.told.className = "es-problem"
        self.told.setAttribute("role", "alert")
        self.told.textContent = message
        if self.browser:
            self.root.parentNode.insertBefore(self.told, self.root)

    def teardown(self):
        self.tell(None)
        for target, name, handler in self.listeners:
            try:
                if self.browser:
                    target.removeEventListener(name, handler)
                elif hasattr(target, "listeners"):
                    bucket = target.listeners.get(name)
                    if bucket and handler in bucket:
                        bucket.remove(handler)
            except Exception:
                pass
        self.listeners.clear()
        for proxy in self.proxies:
            try:
                proxy.destroy()
            except Exception:
                pass
        self.proxies.clear()

    def discard(self, parent, node):
        """Take an element off the page. In a browser it is marked as leaving
        first, so that the page's style sheet can show it go."""
        if self.remote_page is not None:
            self.remote_page.leave(parent, node)
            return
        if not self.browser:
            parent.removeChild(node)
            return
        js = self.js
        self.hand_on(node)
        try:
            still = bool(js.matchMedia("(prefers-reduced-motion: reduce)").matches)
        except Exception:  # noqa: BLE001 - an old browser: just remove it
            still = True
        if still:
            parent.removeChild(node)
            return

        def gone(*_):
            if node.parentNode is not None:  # the page may have been run again meanwhile
                node.parentNode.removeChild(node)

        from pyodide.ffi import create_once_callable  # noqa: PLC0415
        node.setAttribute("data-leaving", "true")
        js.setTimeout(create_once_callable(gone), LEAVING)

    def detach(self, parent, node):
        if self.remote_page is not None:
            self.remote_page.leave(parent, node)
        else:
            parent.removeChild(node)

    def active(self):
        """Whatever on the page has the reader's attention, if this is a browser."""
        if not self.browser:
            return None
        try:
            return self.document.activeElement
        except Exception:  # noqa: BLE001
            return None

    def attend(self, element):
        """Give the reader's attention back to an element that was moved."""
        if element is None:
            return
        try:
            if bool(element.isConnected) and self.document.activeElement != element:
                element.focus()
        except Exception:  # noqa: BLE001 - not worth stopping for
            pass

    def hand_on(self, node):
        """If the reader's attention is inside an element that is going, give it
        to the element after it, or the one before, so that it is not lost."""
        try:
            active = self.document.activeElement
            if active is None or not bool(node.contains(active)):
                return
            for neighbour in (node.nextElementSibling, node.previousElementSibling):
                while neighbour is not None and neighbour.hasAttribute("data-leaving"):
                    neighbour = neighbour.nextElementSibling
                if neighbour is None:
                    continue
                target = neighbour.querySelector("input, button, [contenteditable]") or neighbour
                target.focus()
                return
        except Exception:  # noqa: BLE001 - not worth stopping for
            pass

    def listen(self, node, name, handler):
        if self.browser:
            proxy = self.create_proxy(handler)
            self.proxies.append(proxy)
            self.listeners.append((node, name, proxy))
            node.addEventListener(name, proxy)
        else:
            self.listeners.append((node, name, handler))
            node.addEventListener(name, handler)

    def keep_inside(self):
        """A mounted program's elements stay inside the element it is mounted in."""
        for prop, value in (("contain", "layout paint"), ("isolation", "isolate")):
            if self.browser:
                self.root.style.setProperty(prop, value)
            else:
                self.root.set_style(prop, value)
        self.root.setAttribute("tabindex", "-1")

    def holds_attention(self):
        active = self.document.activeElement
        if active is None:
            return False
        if self.browser:
            return bool(self.root.contains(active))
        while active is not None:
            if active is self.root:
                return True
            active = active.parent
        return False

    def own_id(self, slug):
        return f"mounted-{slug}" if self.scoped and slug else slug

    def within(self, slug):
        if self.browser:
            return self.root.querySelector(f'[id="{self.own_id(slug)}"]')
        waiting = [self.root]
        while waiting:
            node = waiting.pop()
            if node.attributes.get("id") == self.own_id(slug):
                return node
            waiting.extend(node.children)
        return None

    def bring_into_view(self, node):
        """Move the mounted element's own scrolling, never the page around it."""
        if self.browser:
            self.root.scrollTop += node.getBoundingClientRect().top - self.root.getBoundingClientRect().top
        else:
            self.document.scrolled_to = node

    def keep(self, key, line):
        if self.memory is not None:
            self.memory[key] = line
            return
        if self.remote_page is not None:
            self.remote_page.keep(key, line)
            return
        if not self.browser:
            STORE[key] = line
            return
        try:
            self.js.localStorage.setItem(PREFIX + key, line)
        except Exception:  # noqa: BLE001 - storage can be switched off or full
            raise EnglishError(f'The browser would not remember "{key}".',
                               stage="run", recoverable=True) from None

    def kept(self, key):
        if self.memory is not None:
            return self.memory.get(key)
        if self.remote_page is not None:
            return self.remote_page.memory.get(key)
        if not self.browser:
            return STORE.get(key)
        try:
            line = self.js.localStorage.getItem(PREFIX + key)
        except Exception:
            return None
        return None if line is None else str(line)

    def forget(self, key):
        if self.memory is not None:
            self.memory.pop(key, None)
            return
        if self.remote_page is not None:
            self.remote_page.forget(key)
            return
        if not self.browser:
            STORE.pop(key, None)
            return
        try:
            self.js.localStorage.removeItem(PREFIX + key)
        except Exception:
            pass

    def set_title(self, title):
        if self.scoped:
            return
        if self.remote_page is not None:
            self.remote_page.title = title
            self.remote_page.note("title", title)
            return
        if self.browser:
            self.document.title = title
        else:
            self.document.title = title

    def set_description(self, desc):
        if self.scoped:
            return
        if self.remote_page is not None:
            self.remote_page.description = desc
            self.remote_page.note("desc", desc)
            return
        if self.browser:
            meta = self.document.querySelector('meta[name="description"]')
            if meta is None:
                meta = self.document.createElement("meta")
                meta.setAttribute("name", "description")
                self.document.head.appendChild(meta)
            meta.setAttribute("content", desc)
        else:
            self.document.description = desc

    def set_theme(self, mode):
        if self.scoped:
            return
        if self.remote_page is not None:
            self.remote_page.theme = mode
            self.remote_page.note("theme", mode)
            return
        if self.browser:
            root_el = self.document.documentElement
            if mode == "system":
                root_el.removeAttribute("data-theme")
            else:
                root_el.setAttribute("data-theme", mode)
        else:
            self.document.theme = mode

    def set_css(self, css):
        if self.scoped:
            return
        if self.remote_page is not None:
            self.remote_page.css = css
            self.remote_page.note("css", css)
            return
        if self.browser:
            tag = self.document.getElementById(STYLE_ELEMENT_ID)
            if tag is None:
                tag = self.document.createElement("style")
                tag.setAttribute("id", STYLE_ELEMENT_ID)
                self.document.head.appendChild(tag)
            tag.textContent = css
        else:
            self.document.css = css

    def set_route(self, path):
        if self.scoped:
            self.route = path
            return
        if self.remote_page is not None:
            self.remote_page.route = path
            self.remote_page.history.append(path)
            self.remote_page.note("route", path)
            return
        if self.browser:
            wanted = "#" + path
            if str(self.js.window.location.hash) != wanted:
                self.js.window.location.hash = wanted
        else:
            self.document.route = path
            if not self.document.history or self.document.history[-1] != path:
                self.document.history.append(path)

    def read_browser_route(self):
        if self.scoped:
            return self.route
        if self.browser:
            raw = str(self.js.window.location.hash or "")
            if raw.startswith("#"):
                raw = raw[1:]
            return _normalize_route(raw) if raw else "/"
        return getattr(self.document, "route", "/")

    def set_node_style(self, node, prop, value):
        if prop not in web_style.ALLOWED_INLINE_PROPS:
            return
        if self.scoped and value is not None and _FETCHING_STYLE.search(str(value)):
            value = ""
        if self.browser:
            if value is None or value == "":
                node.style.removeProperty(prop)
            else:
                node.style.setProperty(prop, str(value))
        else:
            node.set_style(prop, value)

    def focus_node(self, node):
        if self.scoped and not self.holds_attention():
            return
        if self.remote_page is not None:
            self.remote_page.note("focus", node.id)
            return
        try:
            node.focus()
        except Exception:
            pass

    def add_font_url(self, url):
        if self.scoped:
            return
        safe = web_style.validate_font_url(url)
        if not safe:
            return
        if self.remote_page is not None:
            return
        if self.browser:
            existing = self.document.querySelectorAll('link[rel="stylesheet"]')
            for i in range(int(getattr(existing, "length", 0))):
                if str(existing.item(i).getAttribute("href") or "") == safe:
                    return
            link = self.document.createElement("link")
            link.setAttribute("rel", "stylesheet")
            link.setAttribute("href", safe)
            self.document.head.appendChild(link)
        else:
            if safe not in self.document.font_urls:
                self.document.font_urls.append(safe)

    def scroll_top(self):
        if self.scoped:
            self.root.scrollTop = 0
            return
        if self.remote_page is not None:
            return
        if self.browser:
            try:
                self.js.window.scrollTo(0, 0)
            except Exception:
                pass
        else:
            self.document.scrolled_top = True

    def scroll_anchor(self, anchor_id):
        slug = web_style.slugify(anchor_id)
        if self.scoped:
            target = self.within(slug)
            if target is not None:
                self.bring_into_view(target)
            return
        if self.remote_page is not None:
            return
        if self.browser:
            try:
                target = self.document.getElementById(slug)
                if target is not None:
                    target.scrollIntoView({"behavior": "smooth", "block": "start"})
            except Exception:
                pass
        else:
            self.document.scrolled_anchor = slug

    def scroll_node(self, node):
        if self.scoped:
            self.bring_into_view(node)
            return
        if self.remote_page is not None:
            self.remote_page.note("scroll", node.id)
            return
        try:
            if self.browser:
                node.scrollIntoView({"behavior": "smooth", "block": "nearest"})
            else:
                node.scrollIntoView()
        except Exception:
            pass

    def copy_text(self, text):
        if self.remote_page is not None:
            self.remote_page.clipboard = text
            self.remote_page.note("copy", text)
            return
        if self.browser:
            try:
                self.js.navigator.clipboard.writeText(text)
            except Exception:
                pass
        else:
            self.document.clipboard = text

    def download_file(self, content, filename):
        if self.remote_page is not None:
            self.remote_page.downloads.append((filename, content))
            self.remote_page.note("download", filename, content)
            return
        if self.browser:
            try:
                blob = self.js.Blob.new([content], {"type": "text/plain;charset=utf-8"})
                url = self.js.URL.createObjectURL(blob)
                anchor = self.document.createElement("a")
                anchor.setAttribute("href", url)
                anchor.setAttribute("download", filename)
                self.document.body.appendChild(anchor)
                anchor.click()
                anchor.remove()
                self.js.URL.revokeObjectURL(url)
            except Exception:
                pass
        else:
            self.document.downloads.append((filename, content))

    def sync_dialog(self, node, opened):
        if self.scoped:
            if opened:
                node.setAttribute("open", "")
            else:
                node.removeAttribute("open")
            node.open = opened
            return
        if self.remote_page is not None:
            node.open = opened
            self.remote_page.note("dialog", node.id, bool(opened))
            return
        if self.browser:
            is_open = bool(getattr(node, "open", False))
            if opened and not is_open:
                try:
                    node.showModal()
                except Exception:
                    node.setAttribute("open", "")
            elif not opened and is_open:
                try:
                    node.close()
                except Exception:
                    node.removeAttribute("open")
        else:
            if opened:
                node.showModal()
            else:
                node.close()


def _normalize_route(path):
    text = str(path).strip()
    if text.startswith("#"):
        text = text[1:]
    if not text:
        return "/"
    if not text.startswith("/"):
        text = "/" + text
    return text


_CTRL_RE = re.compile(r"[\x00-\x20]+")
_FETCHING_STYLE = re.compile(r"url\s*\(|image\s*\(|image-set\s*\(|cross-fade\s*\(|\\|@", re.IGNORECASE)
_SAFE_DATA_IMG_RE = re.compile(r"^data:image/(?:png|jpeg|jpg|gif|webp|avif);", re.IGNORECASE)


def _safe(address, pictures=False):
    address = str(address).strip()
    cleaned = _CTRL_RE.sub("", address)
    head = cleaned.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    if ":" not in head:
        return address
    scheme = head.split(":", 1)[0].lower()
    if scheme in ("http", "https") or (scheme == "mailto" and not pictures):
        return address
    if pictures and _SAFE_DATA_IMG_RE.match(cleaned):
        return address
    return ""


def _state(world):
    state = world.libraries[NAME]
    if "backend" not in state:
        mounted_in, memory = _MOUNT_STACK[-1] if world.hosted and _MOUNT_STACK else (None, {})
        mount = mounted_in if world.hosted else state.get("mount_node")
        headless = bool(state.get("headless") or _HEADLESS_DEPTH > 0 or world.hosted and mount is None)
        remote = (None, None) if world.hosted else (state.get("remote_canvas"), state.get("remote_page"))
        state["backend"] = Backend(*remote, mount, headless=headless)
        if world.hosted:
            state["backend"].memory = memory
            state["backend"].scoped = True
            state["backend"].go_to = lambda path: navigate(world, path)
            if mount is not None:
                state["backend"].keep_inside()
        state["bound"] = {}
        state["order"] = {}
        state["choices"] = set()
        state["lists"] = {}
        state["live"] = False
        state["problems"] = []
        state["canvases"] = {}
        state["shown_meta"] = {}
        state.setdefault("palettes", {})
        state.setdefault("fonts", {})
        state.setdefault("looks", {})
        state.setdefault("watched_press", set())

        def on_async_error(error, message):
            state["problems"].append(message)
            state["backend"].tell(message)
            world.out(f"That could not be done: {message}")

        world.on_async_error = on_async_error
    return state


def _look_contrast(state, palette, level):
    """What the looks alone get wrong, worked out again only when a look, a color or the level changed."""
    asked = (level, palette, list((state.get("looks") or {}).values()))
    kept = state.setdefault("look_contrast", [])
    for earlier, findings in kept:
        if earlier == asked:
            return findings
    findings = _accessibility.check_contrast(state.get("looks"), palette, level)
    kept[:] = [*kept[-1:], (asked, findings)]
    return findings


def _runtime_contrast(world, state):
    level = state.get("contrast_level")
    active = world.globals.vars.get("\0page:palette")
    palette = (state.get("palettes") or {}).get(active)
    if not level or not palette:
        state["runtime_contrast"] = ()
        return
    theme = world.globals.vars.get("\0page:theme", "system")
    modes = ("light", "dark") if theme == "system" else (theme,)
    findings = []
    for mode in modes:
        tokens = palette.get(mode) or {}
        selected = {"light": tokens, "dark": tokens}
        findings.extend(
            finding for finding in _look_contrast(state, selected, level)
            if finding.mode == mode and not finding.empirical
        )
    failing_looks = {finding.subject for finding in findings}
    tree = []
    omitted = _omitted_serials(world, [binding.thing for binding in state.get("bound", {}).values()])
    for binding in state.get("bound", {}).values():
        thing = binding.thing
        holder = thing.fields.get(INSIDE.get(binding.kind, "panel"))
        style = tuple(thing.fields.get("\0style") or ())
        name = getattr(thing, "name", None) or f"{binding.kind} {thing.serial}"
        tree.append({
            "id": thing.serial,
            "parent": holder.serial if holder is not None and not holder.removed else None,
            "kind": binding.kind,
            "ancestors": tuple(world.ancestors(thing.kind)),
            "name": name,
            "look": thing.fields.get("look"),
            "layers": tuple(thing.fields.get("\0layers") or ()),
            "style": style,
            "inline": bool(style),
            "hidden": ("hidden" in thing.marks or thing.serial in omitted
                       or not style and thing.fields.get("look") in failing_looks),
        })
    kind_looks = dict(world.globals.vars.get("\0page:kind_looks") or ())
    seen = (level, modes, palette, kind_looks, list((state.get("looks") or {}).values()), tree)
    if state.get("runtime_contrast_seen") == seen:
        return
    state["runtime_contrast_seen"] = seen
    findings.extend(_accessibility.check_inherited_contrast(
        tree, state.get("looks"), palette, level,
        kind_looks=kind_looks,
        modes=modes if palette.get("dark") or theme != "system" else ("light",),
    ))
    current = tuple(finding.message for finding in findings)
    reported = state.setdefault("runtime_contrast_reported", set())
    for message in current:
        if message not in reported:
            state.setdefault("problems", []).append(message)
            world.out(f"Accessibility warning: {message}")
            reported.add(message)
    state["runtime_contrast"] = current


def require_contrast(world, level):
    state = _state(world)
    state["contrast_level"] = str(level).upper()
    state["runtime_contrast_reported"] = set()
def _kind(world, thing):
    return world.base_kind(thing.kind, KINDS) or thing.kind


def _omitted_in_tree(world, thing):
    seen = set()
    current = thing
    while current is not None and current.serial not in seen:
        if "omitted" in current.marks:
            return True
        seen.add(current.serial)
        kind = _kind(world, current)
        holder = current.fields.get(INSIDE.get(kind, "panel"))
        current = holder if holder is not None and not holder.removed else None
    return False


def _omitted_serials(world, things):
    """The serials of those that `_omitted_in_tree` holds for, with each holder looked at once."""
    known = {}
    for thing in things:
        passed, current = {}, thing
        while current is not None and current.serial not in known and current.serial not in passed:
            if "omitted" in current.marks:
                known[current.serial] = True
                break
            passed[current.serial] = True
            holder = current.fields.get(INSIDE.get(_kind(world, current), "panel"))
            current = holder if holder is not None and not holder.removed else None
        omitted = current is not None and known.get(current.serial, False)
        known.update(dict.fromkeys(passed, omitted))
    return {serial for serial, omitted in known.items() if omitted}


def _look_class(value):
    return web_style.look_class(value)


class Binding:
    def __init__(self, thing, node, parts, kind=None):
        self.thing = thing
        self.kind = kind or thing.kind
        self.node = node
        self.parts = parts
        self.inside = None
        self.container = None
        self.home = None
        self.choice = False
        self.shown = {}

    def tell(self, key, value, write):
        """Write a value to the page only if it differs from what is there."""
        if self.shown.get(key, _UNSET) != value:
            self.shown[key] = value
            write(value)


_UNSET = object()


def _text(node):
    return lambda value: setattr(node, "textContent", value)


def _flag(node, name):
    def write(value):
        if value:
            node.setAttribute(name, "true")
        else:
            node.setAttribute(name, "false")
    return write


def _watches_pressed(world, thing, kind):
    if kind == "button":
        return True
    anc = set(world.ancestors(thing.kind))
    for reaction in getattr(world, "reactions", ()):
        if reaction.adjective != "pressed" or not reaction.becomes:
            continue
        if reaction.thing is None:
            if reaction.kind in anc:
                return True
        elif reaction.thing is thing:
            return True
        elif isinstance(reaction.thing, str) and world.named.get(reaction.thing) is thing:
            return True
    return False


def _in_app(address):
    return address.startswith(("#/", "/")) and not address.startswith("//")


def _follow_inside(backend, node, address):
    """A link in a mounted program moves within that program, or opens elsewhere."""
    def followed(event=None):
        target = address()
        if not target or not (target.startswith("#") or _in_app(target)):
            return
        if event is not None and hasattr(event, "preventDefault"):
            event.preventDefault()
        if _in_app(target):
            backend.go_to(target)
        else:
            found = backend.within(target[1:])
            if found is not None:
                backend.bring_into_view(found)

    backend.listen(node, "click", followed)


def _new_tab(node, address):
    if address and not (address.startswith("#") or _in_app(address)):
        node.setAttribute("target", "_blank")
        node.setAttribute("rel", "noopener noreferrer")


def _bind_pointer_press(world, backend, thing, target_node):
    def on_click(event):
        px, py = Fraction(0), Fraction(0)
        if event is not None and hasattr(event, "clientX"):
            try:
                ox, oy = 0.0, 0.0
                if backend.browser and hasattr(target_node, "getBoundingClientRect"):
                    rect = target_node.getBoundingClientRect()
                    ox, oy = float(rect.left), float(rect.top)
                px = Fraction(int(round(float(event.clientX) - ox)))
                py = Fraction(int(round(float(event.clientY) - oy)))
            except Exception:
                pass
        def change():
            if "pointer x" in thing.fields:
                thing.fields["pointer x"] = px
            if "pointer y" in thing.fields:
                thing.fields["pointer y"] = py
            thing.marks.add("pressed")
        _act(world, change)
    backend.listen(target_node, "click", on_click)


def _make(world, state, thing):
    backend = state["backend"]
    new = backend.document.createElement
    kind = _kind(world, thing)
    if backend.remote_canvas is not None and kind != "canvas":
        raise EnglishError("The remote canvas backend only supports canvases.", stage="run", recoverable=True)

    def element(tag, css, parent=None):
        node = new(tag)
        node.className = css
        if parent is not None:
            parent.appendChild(node)
        return node

    if kind == "panel":
        node = element("section", "es-panel")
        binding = Binding(thing, node, {
            "title": element("h2", "es-panel-title", node),
            "body": element("div", "es-panel-body", node),
        })
        if _watches_pressed(world, thing, kind):
            _bind_pointer_press(world, backend, thing, node)
            binding.shown["_press_bound"] = True
    elif kind in LANDMARK_TAGS:
        node = element(LANDMARK_TAGS[kind], f"es-{kind}")
        binding = Binding(thing, node, {})
        if _watches_pressed(world, thing, kind):
            _bind_pointer_press(world, backend, thing, node)
            binding.shown["_press_bound"] = True
    elif kind == "dialog":
        node = element("dialog", "es-dialog")
        binding = Binding(thing, node, {})

        def on_close(event):
            if "opened" in thing.marks:
                def change():
                    thing.marks.discard("opened")
                    thing.marks.add("dismissed")
                _act(world, change)

        backend.listen(node, "close", on_close)
        if backend.browser:
            def on_backdrop(event):
                if event.target == node:
                    rect = node.getBoundingClientRect()
                    cx, cy = float(event.clientX), float(event.clientY)
                    if cx < float(rect.left) or cx > float(rect.right) or cy < float(rect.top) or cy > float(rect.bottom):
                        try:
                            node.close()
                        except Exception:
                            pass
            backend.listen(node, "click", on_backdrop)
    elif kind == "expander":
        node = element("details", "es-expander")
        summary = element("summary", "es-expander-summary", node)
        body = element("div", "es-expander-body", node)
        binding = Binding(thing, node, {"summary": summary, "body": body})

        def on_toggle(event):
            opened = bool(getattr(node, "open", False))
            if opened != ("opened" in thing.marks):
                def change():
                    if opened:
                        thing.marks.add("opened")
                    else:
                        thing.marks.discard("opened")
                _act(world, change)

        backend.listen(node, "toggle", on_toggle)
    elif kind == "heading":
        lvl = _as_whole(thing.fields.get("level") or 1) or 1
        lvl = max(1, min(6, lvl))
        binding = Binding(thing, element(f"h{lvl}", "es-heading"), {})
        binding.shown["level"] = lvl
    elif kind == "paragraph":
        binding = Binding(thing, element("p", "es-paragraph"), {})
    elif kind == "quote":
        binding = Binding(thing, element("blockquote", "es-quote"), {})
    elif kind == "prose":
        binding = Binding(thing, element("div", "es-prose"), {})
    elif kind == "badge":
        binding = Binding(thing, element("span", "es-badge"), {})
    elif kind == "divider":
        binding = Binding(thing, element("hr", "es-divider"), {})
    elif kind == "note":
        binding = Binding(thing, element("p", "es-note"), {})
    elif kind == "field":
        node = element("input", "es-field")
        node.setAttribute("type", "text")
        node.setAttribute("autocomplete", "off")
        binding = Binding(thing, node, {})

        def typed(event):
            words = str(node.value)

            def change():
                thing.fields["wording"] = words
                thing.marks.add("changed")
            _act(world, change)

        def keyed(event):
            if str(event.key) == "Enter":
                words = str(node.value)

                def change():
                    thing.fields["wording"] = words
                    thing.marks.add("entered")
                _act(world, change)

        backend.listen(node, "input", typed)
        backend.listen(node, "keydown", keyed)
    elif kind == "editor":
        node = element("textarea", "es-editor")
        binding = Binding(thing, node, {})

        def edited(event):
            words = str(node.value)

            def change():
                thing.fields["wording"] = words
                thing.marks.add("changed")
            _act(world, change)

        backend.listen(node, "input", edited)
    elif kind == "button":
        node = element("button", "es-button")
        node.setAttribute("type", "button")
        binding = Binding(thing, node, {})
        backend.listen(node, "click", lambda event: _act(world, lambda: thing.marks.add("pressed")))
    elif kind == "toggle":
        node = element("label", "es-toggle")
        box = element("input", "es-toggle-input", node)
        box.setAttribute("type", "checkbox")
        box.setAttribute("role", "switch")
        text = element("span", "es-toggle-label", node)
        binding = Binding(thing, node, {"box": box, "label": text})

        def toggled(event):
            val = bool(box.checked)

            def change():
                if val:
                    thing.marks.add("checked")
                else:
                    thing.marks.discard("checked")
                thing.marks.add("changed")
            _act(world, change)

        backend.listen(box, "change", toggled)
    elif kind == "checkbox":
        node = element("label", "es-checkbox")
        box = element("input", "es-checkbox-input", node)
        box.setAttribute("type", "checkbox")
        text = element("span", "es-checkbox-label", node)
        binding = Binding(thing, node, {"box": box, "label": text})

        def checked(event):
            val = bool(box.checked)

            def change():
                if val:
                    thing.marks.add("checked")
                else:
                    thing.marks.discard("checked")
                thing.marks.add("changed")
            _act(world, change)

        backend.listen(box, "change", checked)
    elif kind == "slider":
        node = element("label", "es-slider")
        head = element("span", "es-slider-head", node)
        label_span = element("span", "es-slider-label", head)
        val_span = element("span", "es-slider-value", head)
        inp = element("input", "es-slider-input", node)
        inp.setAttribute("type", "range")
        binding = Binding(thing, node, {"head": head, "label": label_span, "value": val_span, "input": inp})

        def slid(event):
            try:
                num = Fraction(str(inp.value))
            except Exception:
                return

            def change():
                thing.fields["level"] = num
                thing.marks.add("changed")
            _act(world, change)

        backend.listen(inp, "input", slid)
    elif kind == "card":
        node = element("div", "es-card")
        node.setAttribute("role", "listitem")
        box = element("input", "es-card-box", node)
        box.setAttribute("type", "checkbox")
        words = element("span", "es-card-words", node)
        words.setAttribute("contenteditable", "plaintext-only")
        words.setAttribute("role", "textbox")
        words.setAttribute("spellcheck", "false")
        tag = element("span", "es-card-tag", node)
        star = element("button", "es-card-star", node)
        star.setAttribute("type", "button")
        cross = element("button", "es-card-cross", node)
        cross.setAttribute("type", "button")
        cross.setAttribute("title", "Remove")
        cross.textContent = "\u00d7"
        binding = Binding(thing, node, {"box": box, "words": words, "tag": tag, "star": star, "cross": cross})

        def ticked(event):
            if bool(box.checked):
                _act(world, lambda: thing.marks.add("ticked"))
            else:
                _act(world, lambda: thing.marks.discard("ticked"))

        def starred(event):
            if "starred" in thing.marks:
                _act(world, lambda: thing.marks.discard("starred"))
            else:
                _act(world, lambda: thing.marks.add("starred"))

        def edited(event):
            text = " ".join(str(words.textContent).split())
            if text == thing.fields["wording"]:
                if str(words.textContent) != text:
                    words.textContent = text
                return

            def change():
                thing.fields["wording"] = text
                thing.marks.add("reworded")
            _act(world, change)

        def keyed(event):
            key = str(event.key)
            if key == "Enter":
                event.preventDefault()
                words.blur()
            elif key == "Escape":
                words.textContent = thing.fields["wording"]
                words.blur()

        backend.listen(box, "change", ticked)
        backend.listen(star, "click", starred)
        backend.listen(words, "blur", edited)
        backend.listen(words, "keydown", keyed)
        backend.listen(cross, "click", lambda event: _act(world, lambda: thing.marks.add("dismissed")))
    elif kind == "gauge":
        node = element("div", "es-gauge")
        node.setAttribute("role", "progressbar")
        node.setAttribute("aria-valuemin", "0")
        node.setAttribute("aria-valuemax", "100")
        binding = Binding(thing, node, {"bar": element("div", "es-gauge-bar", node)})
    elif kind == "canvas":
        node = element("canvas", "es-canvas")
        node.setAttribute("role", "img")
        binding = Binding(thing, node, {})
        if _watches_pressed(world, thing, kind):
            _bind_pointer_press(world, backend, thing, node)
            binding.shown["_press_bound"] = True
    elif kind == "picture":
        binding = Binding(thing, element("img", "es-picture"), {})
    elif kind == "link":
        binding = Binding(thing, element("a", "es-link"), {})
        if backend.scoped:
            _follow_inside(backend, binding.node, lambda: _safe(thing.fields["target"]))
    elif kind == "table":
        node = element("table", "es-table")
        binding = Binding(thing, node, {
            "title": element("caption", "es-table-title", node),
            "body": element("tbody", "es-table-body", node),
        })
    elif kind == "row":
        node = element("tr", "es-row")
        binding = Binding(thing, node, {})
        if _watches_pressed(world, thing, kind):
            _bind_pointer_press(world, backend, thing, node)
            binding.shown["_press_bound"] = True
    elif kind == "cell":
        binding = Binding(thing, element("td", "es-cell"), {})
    elif kind == "code":
        node = element("pre", "es-code")
        node.setAttribute("tabindex", "0")
        binding = Binding(thing, node, {"body": element("code", "es-code-body", node)})
    elif kind == "menu":
        node = element("select", "es-menu")
        blank = element("option", "es-menu-hint", node)
        blank.setAttribute("value", "")
        blank.setAttribute("disabled", "")
        binding = Binding(thing, node, {"blank": blank})

        def picked(event):
            chosen = str(node.value)
            options = [each for each in world.things.get("option", ())
                       if not each.removed and each.fields.get("menu") is thing]

            def change():
                for each in options:
                    if str(each.serial) == chosen:
                        each.marks.add("picked")
                    else:
                        each.marks.discard("picked")
            _act(world, change)

        backend.listen(node, "change", picked)
    else:
        node = element("option", "es-option")
        node.setAttribute("value", str(thing.serial))
        binding = Binding(thing, node, {})
    binding.kind = kind
    binding.node.setAttribute("data-kind", kind)
    binding.node.setAttribute("data-name", thing.name)
    return binding


def _plain(number):
    number = Fraction(number)
    return str(number.numerator) if number.denominator == 1 else f"{float(number):g}"


def _share(thing):
    level, limit = Fraction(thing.fields["level"]), Fraction(thing.fields["limit"])
    if limit <= 0:
        return 0
    return int(max(Fraction(0), min(Fraction(100), level / limit * 100)))


def _sync_inline_styles(binding, backend):
    thing, node, parts = binding.thing, binding.node, binding.parts
    style_items = thing.fields.get("\0style") or ()
    arrange_items = thing.fields.get("\0arrange") or ()
    outer_map = {}
    inner_map = {}
    body = parts.get("body")
    for prop, val in tuple(style_items) + tuple(arrange_items):
        if body is not None and prop in web_style.LAYOUT_PROPS:
            inner_map[prop] = val
        else:
            outer_map[prop] = val
    prev_outer = binding.shown.get("\0outer_style", {})
    if outer_map != prev_outer:
        for prop in set(prev_outer) - set(outer_map):
            backend.set_node_style(node, prop, "")
        for prop, val in outer_map.items():
            if prev_outer.get(prop) != val:
                backend.set_node_style(node, prop, val)
        binding.shown["\0outer_style"] = outer_map
    if body is not None:
        prev_inner = binding.shown.get("\0inner_style", {})
        if inner_map != prev_inner:
            for prop in set(prev_inner) - set(inner_map):
                backend.set_node_style(body, prop, "")
            for prop, val in inner_map.items():
                if prev_inner.get(prop) != val:
                    backend.set_node_style(body, prop, val)
            binding.shown["\0inner_style"] = inner_map


def _show(world, binding, backend, state):
    thing, node, parts = binding.thing, binding.node, binding.parts
    fields, marks, kind = thing.fields, thing.marks, binding.kind
    form_spec = _form_validation.spec_for(world, thing)
    look = _look_class(fields.get("look"))
    layers = [web_style.layer_class(name) for name in (fields.get("\0layers") or ()) if name]
    container_looks = []
    for name in ([fields.get("look")] + list(fields.get("\0layers") or ())):
        definition = (state.get("looks") or {}).get(str(name).lower()) if name else None
        if definition and definition.get("containers"):
            container_looks.append(str(name).lower())
    kind_looks = dict(world.globals.vars.get("\0page:kind_looks") or ())
    for ancestor in world.ancestors(thing.kind):
        name = kind_looks.get(ancestor)
        definition = (state.get("looks") or {}).get(str(name).lower()) if name else None
        if definition and definition.get("containers"):
            container_looks.append(str(name).lower())
    container_classes = [web_style.container_class(name) for name in container_looks]
    container_classes = list(dict.fromkeys(container_classes))
    look_definitions = [(state.get("looks") or {}).get(name) for name in container_looks]
    host_container = web_style.can_host_container_query(kind, look_definitions)
    if container_classes and not host_container:
        if binding.container is None:
            binding.container = backend.document.createElement("div")
            binding.container.className = "es-self-container"
            binding.container.appendChild(node)
            binding.inside = None
        binding.container.className = "es-self-container " + " ".join(container_classes)
    elif binding.container is not None:
        if binding.inside is not None:
            binding.inside.insertBefore(node, binding.container)
            binding.inside.removeChild(binding.container)
        else:
            binding.container.removeChild(node)
        binding.container = None
        binding.inside = None
    clickable = kind in ("panel", "header", "navigation", "sidebar", "article", "footer", "row", "canvas") and _watches_pressed(world, thing, kind)
    classes = [f"es-{kind}"]
    if look:
        classes.append(look)
    classes.extend(layers)
    if host_container:
        classes.extend(container_classes)
    if clickable:
        classes.append("es-clickable")
    css = " ".join(classes)
    binding.tell("className", css, lambda value: setattr(node, "className", value))
    if clickable:
        if kind != "canvas":
            binding.tell("clickable_role", True, lambda _: (
                node.setAttribute("role", "button"),
                node.setAttribute("tabindex", "0"),
            ))
        if not binding.shown.get("_press_bound"):
            _bind_pointer_press(world, backend, thing, node)
            binding.shown["_press_bound"] = True
    kind_looks = world.globals.vars.get("\0page:kind_looks") or ()
    if kind_looks:
        chain = " ".join(web_style.slugify(k) for k in world.ancestors(thing.kind))
        binding.tell("kind_chain", chain, lambda value: node.setAttribute("data-kind-chain", value))
    binding.tell("hidden", "hidden" in marks, lambda value: setattr(node, "hidden", value))
    if "anchor" in fields:
        anchor = fields.get("anchor")
        slug = backend.own_id(web_style.slugify(anchor)) if anchor else ""
        if slug or binding.shown.get("anchor"):
            binding.tell("anchor", slug, lambda value: (
                node.setAttribute("id", value) if value else node.removeAttribute("id")))
    _sync_inline_styles(binding, backend)
    if kind == "panel":
        title = fields.get("title")
        binding.tell("title", title or "", _text(parts["title"]))
        binding.tell("titled", title is None, lambda value: setattr(parts["title"], "hidden", value))
    elif kind in LANDMARK_TAGS:
        title = fields.get("title")
        if title is not None:
            binding.tell("aria_label", title, lambda value: node.setAttribute("aria-label", value))
    elif kind == "dialog":
        title = fields.get("title")
        if title is not None:
            binding.tell("aria_label", title, lambda value: node.setAttribute("aria-label", value))
        opened = "opened" in marks
        was_open = bool(binding.shown.get("opened", False))

        def sync_opened(value):
            backend.sync_dialog(node, value)
            if was_open and not value:
                opener = fields.get("opener")
                opener_binding = state["bound"].get(getattr(opener, "serial", None)) if opener is not None else None
                if opener_binding is not None:
                    opener_binding.node.focus()

        binding.tell("opened", opened, sync_opened)
    elif kind == "expander":
        binding.tell("summary", fields.get("summary") or "", _text(parts["summary"]))
        opened = "opened" in marks
        binding.tell("opened", opened, lambda value: setattr(node, "open", value))
    elif kind in ("heading", "paragraph", "quote", "badge", "note"):
        binding.tell("wording", fields["wording"], _text(node))
        if kind == "note":
            binding.tell("quiet", "quiet" in marks, lambda value: (
                node.removeAttribute("role") if value else node.setAttribute("role", "status")))
    elif kind == "prose":
        binding.tell("wording", fields["wording"], lambda value: _render_prose(backend, node, value))
    elif kind == "divider":
        pass
    elif kind == "field":
        wording = fields["wording"]
        if str(node.value) != wording:
            node.value = wording
        fmt_choice = fields.get("format") or "plain"
        html_type = "text" if fmt_choice == "plain" else ("number" if fmt_choice == "numeric" else str(fmt_choice))
        if form_spec is not None and form_spec.input_type != "text":
            html_type = form_spec.input_type
        if form_spec is not None:
            binding.tell("validation:inputmode", form_spec.input_mode, lambda value: (
                node.setAttribute("inputmode", value) if value is not None else node.removeAttribute("inputmode")))
        if html_type != "text" or binding.shown.get("type") not in (None, "text"):
            binding.tell("type", html_type, lambda value: node.setAttribute("type", value))
        if form_spec is not None:
            for name, value in (("min", form_spec.minimum), ("max", form_spec.maximum),
                                ("step", form_spec.step), ("pattern", form_spec.pattern),
                                ("minlength", form_spec.minimum_length),
                                ("maxlength", form_spec.maximum_length)):
                binding.tell("validation:" + name, value, lambda value, name=name: (
                    node.setAttribute(name, value) if value is not None else node.removeAttribute(name)))
        binding.tell("hint", fields.get("hint") or "", lambda value: (
            node.setAttribute("placeholder", value) if value else node.removeAttribute("placeholder"),
            node.setAttribute("aria-label", fields.get("label") or value)
            if fields.get("label") or value else node.removeAttribute("aria-label")))
        binding.tell("label", fields.get("label") or "", lambda value: (
            node.setAttribute("aria-label", value or fields.get("hint") or "")
            if value or fields.get("hint") else node.removeAttribute("aria-label")))
        disabled = "disabled" in marks
        if disabled or binding.shown.get("disabled"):
            binding.tell("disabled", disabled, lambda value: setattr(node, "disabled", value))
        invalid = "invalid" in marks or (form_spec is not None and _form_validation.value_for(world, thing) is None)
        if invalid or binding.shown.get("invalid"):
            binding.tell("invalid", invalid, lambda value: (
                node.setAttribute("aria-invalid", "true") if value else node.removeAttribute("aria-invalid")))
    elif kind == "editor":
        wording = fields["wording"]
        if str(node.value) != wording:
            node.value = wording
        if form_spec is not None and form_spec.input_type == "text":
            for name, value in (("minlength", form_spec.minimum_length),
                                ("maxlength", form_spec.maximum_length)):
                binding.tell("validation:" + name, value, lambda value, name=name: (
                    node.setAttribute(name, value) if value is not None else node.removeAttribute(name)))
        binding.tell("hint", fields.get("hint") or "", lambda value: (
            node.setAttribute("placeholder", value) if value else node.removeAttribute("placeholder"),
            node.setAttribute("aria-label", fields.get("label") or value)
            if fields.get("label") or value else node.removeAttribute("aria-label")))
        binding.tell("label", fields.get("label") or "", lambda value: (
            node.setAttribute("aria-label", value or fields.get("hint") or "")
            if value or fields.get("hint") else node.removeAttribute("aria-label")))
        rows = max(1, _as_whole(fields.get("line count") or 4) or 4)
        binding.tell("rows", rows, lambda value: node.setAttribute("rows", value))
        disabled = "disabled" in marks
        if disabled or binding.shown.get("disabled"):
            binding.tell("disabled", disabled, lambda value: setattr(node, "disabled", value))
        invalid = "invalid" in marks or (form_spec is not None and _form_validation.value_for(world, thing) is None)
        if invalid or binding.shown.get("invalid"):
            binding.tell("invalid", invalid, lambda value: (
                node.setAttribute("aria-invalid", "true") if value else node.removeAttribute("aria-invalid")))
    elif kind == "button":
        binding.tell("label", fields["label"], _text(node))
        if binding.choice:
            binding.tell("chosen", "chosen" in marks, _flag(node, "aria-pressed"))
        disabled = "disabled" in marks
        if disabled or binding.shown.get("disabled"):
            binding.tell("disabled", disabled, lambda value: setattr(node, "disabled", value))
    elif kind in ("toggle", "checkbox"):
        binding.tell("label", fields["label"], _text(parts["label"]))
        checked = "checked" in marks
        if bool(parts["box"].checked) != checked:
            parts["box"].checked = checked
        binding.tell("checked", checked, _flag(node, "data-checked"))
        disabled = "disabled" in marks
        if disabled or binding.shown.get("disabled"):
            binding.tell("disabled", disabled, lambda value: (
                setattr(parts["box"], "disabled", value),
                node.setAttribute("aria-disabled", "true") if value else node.removeAttribute("aria-disabled")))
    elif kind == "slider":
        label = fields.get("label") or ""
        binding.tell("label", label, _text(parts["label"]))
        binding.tell("min", _plain(fields["minimum"]), lambda value: parts["input"].setAttribute("min", value))
        binding.tell("max", _plain(fields["maximum"]), lambda value: parts["input"].setAttribute("max", value))
        binding.tell("step", _plain(fields["step"]), lambda value: parts["input"].setAttribute("step", value))
        level_str = _plain(fields["level"])
        if str(parts["input"].value) != level_str:
            parts["input"].value = level_str
        binding.tell("level_text", level_str, _text(parts["value"]))
        disabled = "disabled" in marks
        if disabled or binding.shown.get("disabled"):
            binding.tell("disabled", disabled, lambda value: setattr(parts["input"], "disabled", value))
    elif kind == "card":
        wording = fields["wording"]
        if str(parts["words"].textContent) != wording:
            parts["words"].textContent = wording
        binding.tell("named", wording, lambda value: (
            parts["box"].setAttribute("aria-label", f"Done: {value}"),
            parts["words"].setAttribute("aria-label", f"Reword: {value}"),
            parts["cross"].setAttribute("aria-label", f"Remove: {value}")))
        ticked = "ticked" in marks
        if bool(parts["box"].checked) != ticked:
            parts["box"].checked = ticked
        binding.tell("ticked", ticked, _flag(node, "data-ticked"))
        tag = fields.get("tag")
        binding.tell("tag", tag or "", _text(parts["tag"]))
        binding.tell("tagged", not tag, lambda value: setattr(parts["tag"], "hidden", value))
        starred = "starred" in marks
        binding.tell("starred", starred, lambda value: (
            _flag(node, "data-starred")(value),
            _flag(parts["star"], "aria-pressed")(value),
            parts["star"].setAttribute("aria-label", f"Star: {wording}"),
            setattr(parts["star"], "textContent", "\u2605" if value else "\u2606")))
    elif kind == "canvas":
        binding.tell("caption", fields.get("caption") or "", lambda value: (
            node.setAttribute("aria-label", value) if value else node.removeAttribute("aria-label")))
    elif kind == "picture":
        source = _safe(fields["source"], pictures=True)
        if backend.scoped and not _SAFE_DATA_IMG_RE.match(_CTRL_RE.sub("", source)):
            source = ""
        binding.tell("source", source, lambda value: node.setAttribute("src", value))
        decorative = "decorative" in marks
        binding.tell("caption", fields.get("caption") or "", lambda value: (
            node.setAttribute("alt", "" if decorative else value)))
        binding.tell("decorative", decorative, lambda value: (
            node.setAttribute("alt", "") if value else node.setAttribute("alt", fields.get("caption") or ""),
            node.setAttribute("aria-hidden", "true") if value else node.removeAttribute("aria-hidden")))
    elif kind == "link":
        binding.tell("wording", fields["wording"], _text(node))
        raw_target = fields["target"]
        safe_target = _safe(raw_target)
        binding.tell("target", safe_target, lambda value: (
            node.setAttribute("href", value) if value else node.removeAttribute("href")))
        outbound = "outbound" in marks
        if outbound or binding.shown.get("outbound"):
            binding.tell("outbound", outbound, lambda value: (
                (node.setAttribute("target", "_blank"), node.setAttribute("rel", "noopener noreferrer"))
                if value else (node.removeAttribute("target"), node.removeAttribute("rel"))))
        if backend.scoped:
            _new_tab(node, safe_target)
        current_route = world.globals.vars.get("\0page:route")
        is_current = "chosen" in marks or (
            current_route is not None
            and safe_target.startswith(("#/", "/")) and not safe_target.startswith("//")
            and _normalize_route(safe_target) == current_route
        )
        if is_current or binding.shown.get("current"):
            binding.tell("current", is_current, lambda value: (
                node.setAttribute("aria-current", "page") if value else node.removeAttribute("aria-current")))
    elif kind == "table":
        title = fields.get("title")
        binding.tell("title", title or "", _text(parts["title"]))
        binding.tell("titled", title is None, lambda value: setattr(parts["title"], "hidden", value))
    elif kind == "row":
        leading = "leading" in marks
        binding.tell("leading", leading, _flag(node, "data-leading"))
        words = tuple(fields.get("words") or ())
        if words:
            def write_words(value):
                items, is_leading = value
                for child in list(node.children):
                    node.removeChild(child)
                role = "columnheader" if is_leading else "cell"
                for text in items:
                    cell = backend.document.createElement("td")
                    cell.className = "es-cell"
                    cell.setAttribute("role", role)
                    cell.textContent = text
                    node.appendChild(cell)
            binding.tell("words", (words, leading), write_words)
        elif binding.shown.get("words"):
            for child in list(node.children):
                node.removeChild(child)
            binding.shown["words"] = None
    elif kind == "cell":
        binding.tell("wording", fields["wording"], _text(node))
        row = fields.get("row")
        heads = row is not None and "leading" in row.marks
        binding.tell("heads", heads, lambda value: node.setAttribute("role", "columnheader" if value else "cell"))
    elif kind == "menu":
        hint = fields.get("hint") or ""
        binding.tell("hint", hint, lambda value: (
            setattr(parts["blank"], "textContent", value),
            node.setAttribute("aria-label", fields.get("label") or value)
            if fields.get("label") or value else node.removeAttribute("aria-label")))
        binding.tell("label", fields.get("label") or "", lambda value: (
            node.setAttribute("aria-label", value or fields.get("hint") or "")
            if value or fields.get("hint") else node.removeAttribute("aria-label")))
        disabled = "disabled" in marks
        if disabled or binding.shown.get("disabled"):
            binding.tell("disabled", disabled, lambda value: setattr(node, "disabled", value))
    elif kind == "code":
        binding.tell("caption", fields.get("caption") or "", lambda value: (
            node.setAttribute("aria-label", value) if value else node.removeAttribute("aria-label")))
        first = _as_whole(fields.get("first line") or 1) or 1
        binding.tell("lines", (fields["wording"], tuple(fields["keywords"]), first), lambda value: _write_code(
            backend, parts["body"], value[2], _code_lines(value[0], value[1])))
    elif kind == "option":
        binding.tell("wording", fields["wording"], _text(node))
        picked = "picked" in marks
        if bool(node.selected) != picked:
            node.selected = picked
    else:
        share = _share(thing)
        binding.tell("share", share, lambda value: (
            parts["bar"].setAttribute("style", f"width: {value}%"),
            node.setAttribute("aria-valuenow", value)))
        binding.tell("spoken", (fields["level"], fields["limit"]), lambda value: node.setAttribute(
            "aria-valuetext", f"{_plain(value[0])} of {_plain(value[1])}"))


_INLINE_PROSE_RE = re.compile(
    r"`([^`]+)`|\*\*([^*]+)\*\*|\*([^*]+)\*|\[([^\]]+)\]\(([^)]+)\)"
)


_DOC_LINK_ROUTES = {
    "./": "#/",
    "index.html": "#/",
    "playground.html": "#/playground",
    "demos.html": "#/demos",
    "todo.html": "#/todo",
    "compare.html": "#/compare",
    "systems.html": "#/systems",
    "proofs.html": "#/proofs",
    "how.html": "#/how",
    "fizzbuzz.html": "#/fizzbuzz",
    "studio.html": "#/studio",
    "reference.html": "#/reference",
    "SYNTAX.md": "#/reference",
    "docs/SYNTAX.md": "#/reference",
    "vulkan.html": "#/vulkan",
    "VULKAN.md": "#/vulkan",
    "docs/VULKAN.md": "#/vulkan",
    "page.html": "#/page",
    "PAGE.md": "#/page",
    "docs/PAGE.md": "#/page",
    "WEB.md": "#/web",
    "docs/WEB.md": "#/web",
    "concerns.html": "#/concerns",
    "CONCERNS.md": "#/concerns",
    "docs/CONCERNS.md": "#/concerns",
    "editors.html": "#/editors",
    "EDITORS.md": "#/editors",
    "docs/EDITORS.md": "#/editors",
    "opposition.html": "#/opposition",
    "OPPOSITION.md": "#/opposition",
    "docs/OPPOSITION.md": "#/opposition",
    "PROOFS.md": "#/proofs-spec",
    "docs/PROOFS.md": "#/proofs-spec",
    "RESEARCH.md": "#/research",
    "docs/RESEARCH.md": "#/research",
    "research.html": "#/research",
    "native.html": "#/native",
    "NATIVE.md": "#/native",
    "docs/NATIVE.md": "#/native",
    "languages.html": "#/languages",
    "LANGUAGES.md": "#/languages",
    "docs/LANGUAGES.md": "#/languages",
    "reader-study.html": "#/reader-study",
    "READER_STUDY.md": "#/reader-study",
    "docs/READER_STUDY.md": "#/reader-study",
    "V1_DESIGN.md": "https://github.com/monstercameron/EnglishScript/blob/main/docs/V1_DESIGN.md",
    "docs/V1_DESIGN.md": "https://github.com/monstercameron/EnglishScript/blob/main/docs/V1_DESIGN.md",
    "REFINEMENTS.md": "https://github.com/monstercameron/EnglishScript/blob/main/docs/REFINEMENTS.md",
    "docs/REFINEMENTS.md": "https://github.com/monstercameron/EnglishScript/blob/main/docs/REFINEMENTS.md",
}


def _rewrite_prose_href(raw):
    clean = str(raw).strip()
    if clean in _DOC_LINK_ROUTES:
        return _DOC_LINK_ROUTES[clean]
    if "#" in clean and not clean.startswith(("#", "http://", "https://")):
        base, _ = clean.split("#", 1)
        if base in _DOC_LINK_ROUTES:
            return _DOC_LINK_ROUTES[base]
    return _safe(clean)


def _split_md_table_row(line):
    row = line.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|") and not row.endswith("\\|"):
        row = row[:-1]
    cells, cell, coded, i = [], "", False, 0
    while i < len(row):
        ch = row[i]
        if ch == "\\" and row[i + 1:i + 2] == "|":
            cell += "|"
            i += 2
            continue
        if ch == "`":
            coded = not coded
        if ch == "|" and not coded:
            cells.append(cell.strip())
            cell = ""
        else:
            cell += ch
        i += 1
    cells.append(cell.strip())
    return cells


def _append_inline_prose(backend, parent, text):
    new = backend.document.createElement
    pos = 0
    for m in _INLINE_PROSE_RE.finditer(text):
        if m.start() > pos:
            span = new("span")
            span.textContent = text[pos:m.start()]
            parent.appendChild(span)
        code_t, bold_t, italic_t, link_label, link_url = m.groups()
        if code_t is not None:
            el = new("code")
            el.textContent = code_t
            parent.appendChild(el)
        elif bold_t is not None:
            el = new("strong")
            el.textContent = bold_t
            parent.appendChild(el)
        elif italic_t is not None:
            el = new("em")
            el.textContent = italic_t
            parent.appendChild(el)
        elif link_label is not None:
            el = new("a")
            el.className = "es-link"
            el.textContent = link_label
            safe_href = _rewrite_prose_href(link_url)
            if safe_href:
                el.setAttribute("href", safe_href)
                if backend.scoped:
                    _new_tab(el, safe_href)
                    _follow_inside(backend, el, lambda target=safe_href: target)
                elif safe_href.lower().startswith(("http://", "https://")):
                    el.setAttribute("target", "_blank")
                    el.setAttribute("rel", "noopener noreferrer")
                elif safe_href.startswith("#") and not safe_href.startswith("#/"):
                    target_id = safe_href[1:]
                    def _jump(event=None, tid=target_id):
                        if event is not None and hasattr(event, "preventDefault"):
                            event.preventDefault()
                        if backend.browser:
                            dest = backend.document.getElementById(tid)
                            if dest is not None:
                                dest.scrollIntoView()
                    backend.listen(el, "click", _jump)
            parent.appendChild(el)
        pos = m.end()
    if pos < len(text):
        if pos == 0:
            parent.textContent = text
        else:
            span = new("span")
            span.textContent = text[pos:]
            parent.appendChild(span)


def _render_prose_snippet(backend, container, tag, code_text):
    new = backend.document.createElement
    fig = new("figure")
    fig.className = "es-snippet"
    pre = new("pre")
    pre.className = "es-code"
    code = new("code")
    code.className = "es-code-body"
    code.textContent = code_text
    pre.appendChild(code)
    fig.appendChild(pre)

    bar = new("div")
    bar.className = "es-snippet-bar"
    has_proof = (
        tag == "englishscript-prove"
        or any(tok in code_text for tok in (
            "In every case,", "By the end,", "works only when", "changes only", "Each time round,"
        ))
    )
    status = new("span")
    status.className = "es-snippet-status"
    status.textContent = "ready"
    live = new("pre")
    live.className = "es-snippet-live"
    live.setAttribute("hidden", "hidden")

    def _run_snippet(event=None, src=code_text):
        from . import sandbox as sandbox_lib
        st, out = sandbox_lib._run_text(src)
        live.removeAttribute("hidden")
        live.className = "es-snippet-live es-prose-refusal" if st == "refused" else "es-snippet-live es-prose-output"
        live.textContent = out or "(no output)"
        status.textContent = st
        status.setAttribute("data-state", "bad" if st == "refused" else "good")

    def _prove_snippet(event=None, src=code_text):
        from . import sandbox as sandbox_lib
        report = sandbox_lib.value_proof_report(None, src)
        failed = "[fails]" in report or "[unknown]" in report or "Promises (" in report or "line " in report and "holds" not in report
        live.removeAttribute("hidden")
        live.className = "es-snippet-live es-prose-refusal" if failed else "es-snippet-live es-prose-output"
        live.textContent = report
        status.textContent = "refused" if failed else "proved"
        status.setAttribute("data-state", "bad" if failed else "good")

    def _open_playground(event=None, src=code_text):
        try:
            backend.keep("playground-snippet", src)
        except Exception:
            pass
        if backend.browser and not backend.scoped and getattr(backend, "js", None) is not None:
            backend.js.window.location.hash = "#/playground"

    if has_proof:
        prove_btn = new("button")
        prove_btn.setAttribute("type", "button")
        prove_btn.className = "es-snippet-btn es-snippet-btn-primary"
        prove_btn.textContent = "Prove it"
        backend.listen(prove_btn, "click", _prove_snippet)
        bar.appendChild(prove_btn)

    run_btn = new("button")
    run_btn.setAttribute("type", "button")
    run_btn.className = "es-snippet-btn" if has_proof else "es-snippet-btn es-snippet-btn-primary"
    run_btn.textContent = "Run it"
    backend.listen(run_btn, "click", _run_snippet)
    bar.appendChild(run_btn)

    play_btn = new("button")
    play_btn.setAttribute("type", "button")
    play_btn.className = "es-snippet-btn"
    play_btn.textContent = "Open in playground"
    backend.listen(play_btn, "click", _open_playground)
    bar.appendChild(play_btn)

    bar.appendChild(status)
    fig.appendChild(bar)
    fig.appendChild(live)
    container.appendChild(fig)


def _render_prose(backend, container, text):
    if backend.browser:
        container.textContent = ""
    else:
        for child in list(container.children):
            container.removeChild(child)
    new = backend.document.createElement
    lines = str(text).replace("\r\n", "\n").split("\n")
    i, n = 0, len(lines)
    while i < n:
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        if stripped.startswith("```"):
            tag = stripped[3:].strip().lower()
            body = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                body.append(lines[i])
                i += 1
            i += 1
            block_text = "\n".join(body)
            if tag in ("englishscript-run", "englishscript-refused", "englishscript-prove"):
                _render_prose_snippet(backend, container, tag, block_text)
            elif tag == "output":
                pre = new("pre")
                pre.className = "es-prose-output"
                pre.textContent = block_text
                container.appendChild(pre)
            elif tag == "refusal":
                pre = new("pre")
                pre.className = "es-prose-refusal"
                pre.textContent = block_text
                container.appendChild(pre)
            elif tag == "ledger":
                box = new("div")
                box.className = "es-prose-ledger"
                if body:
                    head = new("p")
                    head.className = "es-prose-ledger-head"
                    _append_inline_prose(backend, head, body[0])
                    box.appendChild(head)
                if len(body) > 1:
                    pre = new("pre")
                    pre.textContent = "\n".join(body[1:])
                    box.appendChild(pre)
                container.appendChild(box)
            elif tag == "given":
                box = new("div")
                box.className = "es-prose-given"
                for gl in body:
                    if gl.strip():
                        p = new("p")
                        _append_inline_prose(backend, p, gl.strip())
                        box.appendChild(p)
                container.appendChild(box)
            else:
                pre = new("pre")
                pre.className = "es-code"
                code = new("code")
                code.className = "es-code-body"
                code.textContent = block_text
                pre.appendChild(code)
                container.appendChild(pre)
            continue
        if stripped == "---":
            fl = new("p")
            fl.className = "es-fleuron"
            fl.setAttribute("aria-hidden", "true")
            fl.textContent = "\u2766"
            container.appendChild(fl)
            i += 1
            continue
        hm = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if hm:
            lvl = len(hm.group(1))
            title = hm.group(2).strip()
            h = new(f"h{lvl}")
            h.setAttribute("id", backend.own_id(web_style.slugify(title)))
            _append_inline_prose(backend, h, title)
            container.appendChild(h)
            i += 1
            continue
        if stripped.startswith("|") and i + 1 < n and lines[i + 1].strip().startswith("|"):
            rows = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append(_split_md_table_row(lines[i]))
                i += 1
            tbl = new("table")
            tbl.className = "es-table"
            if rows:
                thead = new("thead")
                tr = new("tr")
                tr.className = "es-row"
                tr.setAttribute("data-leading", "true")
                for cell in rows[0]:
                    th = new("th")
                    th.className = "es-cell"
                    _append_inline_prose(backend, th, cell)
                    tr.appendChild(th)
                thead.appendChild(tr)
                tbl.appendChild(thead)
                body_rows = rows[2:] if len(rows) > 1 and all(set(c.replace(":", "").replace("-", "").strip()) == set() for c in rows[1]) else rows[1:]
                tbody = new("tbody")
                for r in body_rows:
                    tr = new("tr")
                    tr.className = "es-row"
                    for cell in r:
                        td = new("td")
                        td.className = "es-cell"
                        _append_inline_prose(backend, td, cell)
                        tr.appendChild(td)
                    tbody.appendChild(tr)
                tbl.appendChild(tbody)
            wrap = new("div")
            wrap.className = "es-table-scroll"
            wrap.appendChild(tbl)
            container.appendChild(wrap)
            continue
        if stripped.startswith(">"):
            q_lines = []
            while i < n and lines[i].strip().startswith(">"):
                q_lines.append(lines[i].strip()[1:].strip())
                i += 1
            bq = new("blockquote")
            _append_inline_prose(backend, bq, " ".join(q_lines))
            container.appendChild(bq)
            continue
        if re.match(r"^([-*]|\d+\.)\s+", stripped):
            ordered = stripped[0].isdigit()
            lst = new("ol" if ordered else "ul")
            while i < n and re.match(r"^\s*([-*]|\d+\.)\s+", lines[i]):
                item_text = re.sub(r"^\s*([-*]|\d+\.)\s+", "", lines[i]).strip()
                i += 1
                while i < n and lines[i].startswith("  ") and lines[i].strip() and not re.match(r"^\s*([-*]|\d+\.)\s+", lines[i]):
                    item_text += " " + lines[i].strip()
                    i += 1
                li = new("li")
                _append_inline_prose(backend, li, item_text)
                lst.appendChild(li)
            container.appendChild(lst)
            continue
        para = []
        while i < n and lines[i].strip():
            cur = lines[i].strip()
            if cur.startswith(("```", ">", "|")) or cur == "---" or re.match(r"^(#{1,4}\s+|[-*]\s+|\d+\.\s+)", cur):
                break
            para.append(cur)
            i += 1
        p = new("p")
        _append_inline_prose(backend, p, " ".join(para))
        container.appendChild(p)


@functools.lru_cache(maxsize=16)
def _highlighter(keywords):
    phrases = sorted({" ".join(word.split()) for word in keywords if word.strip()}, key=len, reverse=True)
    words = "|".join(r"\s+".join(map(re.escape, phrase.split())) for phrase in phrases)
    pieces = [r'(?P<string>"(?:[^"\\]|\\.)*")', r"(?P<number>\b[0-9]+(?:\.[0-9]+)?\b)"]
    if words:
        pieces.append(rf"(?P<keyword>(?<!\w)(?:{words})(?!\w))")
    return re.compile("|".join(pieces), re.IGNORECASE)


def _code_lines(wording, keywords):
    """Each line of a code's wording as its runs: [style, text], the style one of
    text, string, number or keyword."""
    pattern = _highlighter(keywords)
    lines = []
    for line in re.findall(r"[^\n]*\n|[^\n]+", wording) or [""]:
        runs, at = [], 0
        for match in pattern.finditer(line):
            if match.start() > at:
                runs.append(["text", line[at:match.start()]])
            runs.append([match.lastgroup, match.group()])
            at = match.end()
        if at < len(line):
            runs.append(["text", line[at:]])
        lines.append(runs)
    return lines


def _write_code(backend, body, first, lines):
    if backend.remote_page is not None:
        backend.remote_page.code(body, first, lines)
        return
    if backend.browser:
        body.textContent = ""
    else:
        for child in list(body.children):
            body.removeChild(child)
    new = backend.document.createElement
    for index, runs in enumerate(lines):
        line = new("span")
        line.className = "es-code-line"
        line.setAttribute("data-line", str(first + index))
        for style, text in runs:
            run = new("span")
            run.className = f"es-code-{style}"
            run.textContent = text
            line.appendChild(run)
        body.appendChild(line)


def _format_key_chord(key, ctrl=False, meta=False, alt=False, shift=False):
    parts = []
    if ctrl or meta:
        parts.append("Mod")
    if alt:
        parts.append("Alt")
    if shift and len(key) > 1:
        parts.append("Shift")
    if parts:
        return "+".join(parts) + "+" + (key.lower() if len(key) == 1 else key)
    return key


def _match_key_chord(keys, key, ctrl=False, meta=False, alt=False, shift=False):
    if not (ctrl or meta or alt):
        return key if key in keys else None
    candidates = []
    k = key.lower() if len(key) == 1 else key
    if ctrl or meta:
        prefix = "Mod+Shift+" if shift else "Mod+"
        candidates.append(prefix + k)
    if ctrl:
        prefix = "Ctrl+Shift+" if shift else "Ctrl+"
        candidates.append(prefix + k)
    if meta:
        prefix = "Meta+Shift+" if shift else "Meta+"
        candidates.append(prefix + k)
    if alt:
        prefix = "Alt+Shift+" if shift else "Alt+"
        candidates.append(prefix + k)
    for cand in candidates:
        if cand in keys:
            return cand
    return None


def _sync_keyboards(world, state, keyboards):
    backend = state["backend"]
    prev = state.setdefault("keyboards", {})
    live_ids = {kb.serial for kb in keyboards}
    for serial in list(prev):
        if serial not in live_ids:
            prev.pop(serial, None)
            if backend.remote_page is not None:
                backend.remote_page.keys(serial, (), ())
    for kb in keyboards:
        spec = (tuple(kb.fields["keys"]), tuple(kb.fields["typing keys"]))
        if prev.get(kb.serial) != spec:
            prev[kb.serial] = spec
            if backend.remote_page is not None:
                backend.remote_page.keys(kb.serial, spec[0], spec[1])
    if (backend.browser or backend.scoped) and keyboards and not state.get("browser_keys"):
        state["browser_keys"] = True

        def typing_target(target):
            if target is None:
                return False
            tag = str(getattr(target, "tagName", "")).lower()
            return tag in ("input", "textarea", "select") or bool(getattr(target, "isContentEditable", False))

        def on_down(event):
            if getattr(event, "repeat", False):
                return
            key = str(event.key)
            ctrl = bool(getattr(event, "ctrlKey", False))
            meta = bool(getattr(event, "metaKey", False))
            alt = bool(getattr(event, "altKey", False))
            shift = bool(getattr(event, "shiftKey", False))
            in_field = typing_target(getattr(event, "target", None))
            for kb in list(world.things.get("keyboard", ())):
                if kb.removed:
                    continue
                matched = _match_key_chord(kb.fields["keys"], key, ctrl=ctrl, meta=meta, alt=alt, shift=shift)
                if matched is None:
                    continue
                if in_field and matched not in kb.fields["typing keys"] and not (ctrl or meta or alt):
                    continue
                event.preventDefault()
                _fire_key_down(world, kb, matched)

        def on_up(event):
            key = str(event.key)
            ctrl = bool(getattr(event, "ctrlKey", False))
            meta = bool(getattr(event, "metaKey", False))
            alt = bool(getattr(event, "altKey", False))
            shift = bool(getattr(event, "shiftKey", False))
            for kb in list(world.things.get("keyboard", ())):
                if kb.removed:
                    continue
                matched = _match_key_chord(kb.fields["keys"], key, ctrl=ctrl, meta=meta, alt=alt, shift=shift) or (
                    key if key in kb.fields["keys"] else None
                )
                if matched is not None:
                    release_key(world, kb, matched)

        def on_blur(event):
            blur_keys(world)

        if backend.scoped:
            backend.listen(backend.root, "keydown", on_down)
            backend.listen(backend.root, "keyup", on_up)
            backend.listen(backend.root, "focusout", on_blur)
            return
        import js
        backend.listen(js.window, "keydown", on_down)
        backend.listen(js.window, "keyup", on_up)
        backend.listen(js.window, "blur", on_blur)
        backend.listen(js.document, "visibilitychange", on_blur)


def _sync_routers(world, state):
    backend = state["backend"]
    if backend.scoped:
        return
    routers = [t for t in world.things.get("router", ()) if not t.removed]
    if backend.browser and routers and not state.get("browser_router"):
        import js
        state["browser_router"] = True
        initial = backend.read_browser_route()
        if initial != "/":
            world.globals.vars["\0page:route"] = initial
            for r in routers:
                r.fields["path"] = initial

        def on_hash(event):
            path = backend.read_browser_route()
            if path != world.globals.vars.get("\0page:route", "/"):
                navigate(world, path)
                landed = world.globals.vars.get("\0page:route", "/")
                if landed != path:
                    backend.set_route(landed)

        backend.listen(js.window, "hashchange", on_hash)


def _sync_page_meta(world, state, backend):
    shown = state["shown_meta"]
    gvars = world.globals.vars
    title = gvars.get("\0page:title")
    if title is not None and shown.get("title") != title:
        shown["title"] = title
        backend.set_title(title)
    desc = gvars.get("\0page:description")
    if desc is not None and shown.get("description") != desc:
        shown["description"] = desc
        backend.set_description(desc)
    theme = gvars.get("\0page:theme")
    if theme is not None and shown.get("theme") != theme:
        shown["theme"] = theme
        backend.set_theme(theme)
    route = gvars.get("\0page:route")
    if route is not None and shown.get("route") != route:
        shown["route"] = route
        backend.set_route(route)
    font_urls = gvars.get("\0page:font_urls") or ()
    if font_urls and shown.get("font_urls") != font_urls and not world.offline:
        shown["font_urls"] = font_urls
        for url in font_urls:
            backend.add_font_url(url)
    palettes = state.get("palettes") or {}
    fonts = state.get("fonts") or {}
    looks = state.get("looks") or {}
    kind_looks = dict(gvars.get("\0page:kind_looks") or ())
    active_palette = gvars.get("\0page:palette")
    active_font = gvars.get("\0page:font")
    if palettes or fonts or looks or kind_looks:
        css = web_style.generate_css(palettes, active_palette, fonts, active_font, looks, kind_looks)
        if shown.get("css") != css:
            shown["css"] = css
            backend.set_css(css)


def _flush_actions(world, state, backend):
    actions = world.globals.vars.get("\0page:actions")
    if not actions:
        return
    world.globals.vars["\0page:actions"] = ()
    bound = state["bound"]
    for op, payload in actions:
        if op == "focus":
            binding = bound.get(payload)
            if binding is not None:
                target = binding.parts.get("box") or binding.parts.get("input") or binding.node
                backend.focus_node(target)
        elif op == "scroll":
            binding = bound.get(payload)
            if binding is not None:
                backend.scroll_node(binding.node)
        elif op == "scroll_top":
            backend.scroll_top()
        elif op == "scroll_anchor":
            backend.scroll_anchor(payload)
        elif op == "copy" and not world.offline:
            backend.copy_text(payload)
        elif op == "download" and not world.offline:
            backend.download_file(payload[0], payload[1])


def sync(world):
    state = _state(world)
    _invalidate_guarded_route_mounts(world, state)
    backend, bound, order = state["backend"], state["bound"], state["order"]
    keyboards = sorted(
        (thing for thing in world.things.get("keyboard", ()) if not thing.removed),
        key=lambda thing: thing.serial,
    )
    _sync_keyboards(world, state, keyboards)
    _sync_routers(world, state)
    _sync_page_meta(world, state, backend)
    by_serial = {}
    for kind in VISUAL_KINDS:
        for thing in world.things.get(kind, ()):
            if not thing.removed and thing.serial not in by_serial:
                by_serial[thing.serial] = thing
    things = sorted(by_serial.values(), key=lambda thing: thing.serial)
    omitted = _omitted_serials(world, things)
    for thing in things:
        if thing.serial in omitted:
            continue
        if thing.serial not in bound:
            bound[thing.serial] = _make(world, state, thing)
        else:
            existing = bound[thing.serial]
            if existing.kind == "heading":
                lvl = max(1, min(6, _as_whole(thing.fields.get("level") or 1) or 1))
                if existing.shown.get("level") != lvl:
                    if existing.inside is not None:
                        existing.inside.removeChild(existing.container or existing.node)
                        existing.inside = None
                    bound[thing.serial] = _make(world, state, thing)
    present = {thing.serial for thing in things}
    for serial in [serial for serial in bound if serial not in present]:
        binding = bound.pop(serial)
        if binding.inside is not None:
            backend.discard(binding.inside, binding.container or binding.node)
        order.pop(serial, None)
        state["lists"].pop(serial, None)
        state["choices"].discard(serial)
    renderable = [thing for thing in things if thing.serial not in omitted]
    renderable_serials = {thing.serial for thing in renderable}
    wanted = {ROOT: []}
    wanted.update((thing.serial, []) for thing in renderable if bound[thing.serial].kind in HOLDERS)
    for thing in things:
        if thing.serial not in renderable_serials:
            binding = bound.get(thing.serial)
            if binding is not None:
                binding.home = None
                if binding.inside is not None:
                    backend.detach(binding.inside, binding.container or binding.node)
                    binding.inside = None
            continue
        binding = bound[thing.serial]
        bkind = binding.kind
        holder = thing.fields.get(INSIDE.get(bkind, "panel"))
        home = holder.serial if holder is not None and holder.serial in wanted else ROOT
        if bkind in INSIDE and home == ROOT:
            home = None
        if bkind == "cell" and holder is not None and holder.fields.get("words"):
            raise EnglishError("A row can't have both words and cells.", stage="run", recoverable=True)
        if world.is_kind(thing, "panel") and home != ROOT:
            seen, above = {thing.serial}, holder
            while above is not None and above.serial not in seen:
                seen.add(above.serial)
                above = above.fields.get("panel")
            if above is not None:
                home = ROOT
        binding.home = home
        if home is None:
            if binding.inside is not None:
                binding.inside.removeChild(binding.container or binding.node)
                binding.inside = None
            continue
        wanted[home].append(binding)
        if bkind == "button" and "chosen" in thing.marks:
            state["choices"].add(home)
    for thing in renderable:
        binding = bound[thing.serial]
        binding.choice = binding.kind == "button" and binding.home in state["choices"]
        _show(world, binding, backend, state)
    active = backend.active()
    for home, bindings in wanted.items():
        if home == ROOT:
            parent = backend.root
        else:
            part = HOLDERS[bound[home].kind]
            parent = bound[home].node if part is None else bound[home].parts[part]
        bindings.sort(key=lambda binding: (
            Fraction(binding.thing.fields.get("order") or 0),
            world.kept_order.get(binding.thing.serial, (binding.thing.serial, 0)),
            binding.thing.serial,
        ))
        now = [binding for binding in order.get(home, ())
               if binding.thing.serial in renderable_serials and binding.home == home and binding.inside is parent]
        for index, binding in enumerate(bindings):
            display_node = binding.container or binding.node
            if index < len(now) and now[index] is binding:
                continue
            if binding in now:
                now.remove(binding)
            if index < len(now):
                parent.insertBefore(display_node, now[index].container or now[index].node)
            else:
                parent.appendChild(display_node)
            now.insert(index, binding)
            binding.inside = parent
        order[home] = bindings
        listed = bool(bindings) and all(binding.kind == "card" for binding in bindings)
        if state["lists"].get(home) != listed:
            state["lists"][home] = listed
            if listed:
                parent.setAttribute("role", "list")
            else:
                parent.removeAttribute("role")
    for thing in renderable:
        if bound[thing.serial].kind == "menu":
            binding = bound[thing.serial]
            blank = binding.parts["blank"]
            none = not any("picked" in each.thing.marks for each in order.get(thing.serial, ()))
            if bool(blank.selected) != none:
                blank.selected = none
    for thing in renderable:
        if bound[thing.serial].kind == "canvas":
            _show_canvas(state, bound[thing.serial])
    for serial in set(state["canvases"]) - renderable_serials:
        del state["canvases"][serial]
    _flush_actions(world, state, backend)
    _runtime_contrast(world, state)
    backend.attend(active)
    if backend.remote_page is not None:
        backend.remote_page.flush()


def _could_not(world, state, error):
    message = getattr(error, "message", None) or str(error)
    state["problems"].append(message)
    state["backend"].tell(message)
    world.out(f"That could not be done: {message}")


def _act(world, change):
    """Something a person did: change the world, let the program answer, show the result."""
    state = _state(world)
    try:
        with _sandbox.turn(world):
            try:
                world.event(change)
                state["backend"].tell(None)
            except EnglishError as error:
                _could_not(world, state, error)
            finally:
                _settle(world)
                if world.strands is not None and world.strands.strands:
                    world.strands.wake_async()
    except EnglishError as error:
        if not world.sandboxed:
            raise
        _could_not(world, state, error)


def _settle(world):
    """Momentary adjectives are over once the program has answered them."""
    for kind, adjectives in MOMENTARY.items():
        for thing in world.things.get(kind, ()):
            thing.marks.difference_update(adjectives)
    if _state(world)["live"]:
        sync(world)


# ------------------------------------------------------- what the compiler calls


def _as_whole(value):
    if type(value) is int:
        return value
    if type(value) is not Fraction:
        value = Fraction(value)
    return value.numerator if value.denominator == 1 else None


def _whole(value, name, least, most):
    number = _as_whole(value)
    if number is None or not least <= number <= most:
        raise EnglishError(f"{name} has to be a whole number from {least} to {most}.",
                           stage="run", recoverable=True)
    return number



def _integer(value, name):
    number = _as_whole(value)
    if number is None:
        raise EnglishError(f"{name} has to be a whole number.", stage="run", recoverable=True)
    return number


def _shade(value):
    if isinstance(value, str):
        names = {"white": 0, "light gray": 1, "dark gray": 2, "black": 3}
        if value.lower() in names:
            return names[value.lower()]
        raise EnglishError("The shade has to be white, light gray, dark gray or black.",
                           stage="run", recoverable=True)
    return _whole(value, "The shade", 0, 3)


def verb_move_the_pen(world, left, top):
    x = _integer(left, "The left column")
    y = _integer(top, "The top row")
    _state(world)["pen"] = (x, y)


def verb_draw_the_row(world, pixels, canvas, left, top):
    state = _state(world)
    entry = _canvas(state, canvas)
    width, height = entry["size"]
    pen_x, pen_y = state.get("pen", (0, 0))
    x = pen_x + _integer(left, "The left column")
    y = pen_y + _integer(top, "The top row")
    legend = {character: shade for shade, characters in enumerate(("0wW", "1:lL", "2+dD", "3#bB"))
              for character in characters}
    for offset, character in enumerate(pixels):
        if character in " .·":
            continue
        if character not in legend:
            raise EnglishError(f"The row contains an unknown character {character!r}.",
                               stage="run", recoverable=True)
        column = x + offset
        if 0 <= column < width and 0 <= y < height:
            index = y * width + column
            shade = legend[character]
            if entry["pixels"][index] != shade:
                entry["pixels"][index] = shade
                entry["dirty"] = True

def _canvas(state, canvas):
    from ..runtime import alive
    canvas = alive(canvas)
    measured = canvas.fields["width"], canvas.fields["height"]
    entry = state["canvases"].get(canvas.serial)
    if entry is not None and entry["measured"][0] is measured[0] and entry["measured"][1] is measured[1]:
        return entry
    width = _whole(measured[0], "The canvas width", 1, 1024)
    height = _whole(measured[1], "The canvas height", 1, 1024)
    if entry is None or entry["size"] != (width, height):
        entry = {"size": (width, height), "pixels": bytearray(width * height), "dirty": True}
        state["canvases"][canvas.serial] = entry
    entry["measured"] = measured
    return entry


def verb_fill(world, canvas, left, top, width, height, shade):
    state = _state(world)
    entry = _canvas(state, canvas)
    pen_x, pen_y = state.get("pen", (0, 0))
    left, top = left + pen_x, top + pen_y
    canvas_width, canvas_height = entry["size"]
    x = _whole(left, "The left column", 0, canvas_width - 1)
    y = _whole(top, "The top row", 0, canvas_height - 1)
    width = _whole(width, "The fill width", 1, canvas_width - x)
    height = _whole(height, "The fill height", 1, canvas_height - y)
    shade = _shade(shade)
    line = bytes([shade]) * width
    pixels = entry["pixels"]
    for row in range(y, y + height):
        start = row * canvas_width + x
        if pixels[start:start + width] != line:
            pixels[start:start + width] = line
            entry["dirty"] = True


def verb_paint(world, canvas, column, down, shade):
    state = _state(world)
    entry = _canvas(state, canvas)
    pen_x, pen_y = state.get("pen", (0, 0))
    column, down = column + pen_x, down + pen_y
    width, height = entry["size"]
    x = _whole(column, "The column", 0, width - 1)
    y = _whole(down, "The row", 0, height - 1)
    shade = _shade(shade)
    index = y * width + x
    if entry["pixels"][index] != shade:
        entry["pixels"][index] = shade
        entry["dirty"] = True


def verb_trace(world, canvas, start_column, start_row, finish_column, finish_row, shade):
    state = _state(world)
    entry = _canvas(state, canvas)
    pen_x, pen_y = state.get("pen", (0, 0))
    start_column, start_row = start_column + pen_x, start_row + pen_y
    finish_column, finish_row = finish_column + pen_x, finish_row + pen_y
    width, height = entry["size"]
    x = _whole(start_column, "The start column", 0, width - 1)
    y = _whole(start_row, "The start row", 0, height - 1)
    end_x = _whole(finish_column, "The finish column", 0, width - 1)
    end_y = _whole(finish_row, "The finish row", 0, height - 1)
    shade = _shade(shade)
    dx, dy = abs(end_x - x), -abs(end_y - y)
    step_x = 1 if x < end_x else -1
    step_y = 1 if y < end_y else -1
    error = dx + dy
    pixels = entry["pixels"]
    while True:
        index = y * width + x
        if pixels[index] != shade:
            pixels[index] = shade
            entry["dirty"] = True
        if x == end_x and y == end_y:
            break
        twice = 2 * error
        if twice >= dy:
            error += dy
            x += step_x
        if twice <= dx:
            error += dx
            y += step_y


def verb_shade(world, canvas, column, down, vertices, shade):
    state = _state(world)
    entry = _canvas(state, canvas)
    pen_x, pen_y = state.get("pen", (0, 0))
    column, down = column + pen_x, down + pen_y
    width, height = entry["size"]
    def integer(value, name):
        number = _as_whole(value)
        if number is None:
            raise EnglishError(f"{name} has to be a whole number.", stage="run", recoverable=True)
        return number
    x = integer(column, "The origin column")
    y = integer(down, "The origin row")
    if len(vertices) < 6 or len(vertices) % 2:
        raise EnglishError("The vertices have to contain at least three pairs of coordinates.",
                           stage="run", recoverable=True)
    points = []
    for i in range(0, len(vertices), 2):
        px = x + integer(vertices[i], "A vertex column")
        py = y + integer(vertices[i + 1], "A vertex row")
        points.append((_whole(px, "A vertex column", 0, width - 1),
                       _whole(py, "A vertex row", 0, height - 1)))
    shade = _shade(shade)
    edges = list(zip(points, points[1:] + points[:1]))
    pixels = entry["pixels"]
    def paint(px, py):
        index = py * width + px
        if pixels[index] != shade:
            pixels[index] = shade
            entry["dirty"] = True
    row = bytes([shade]) * width
    scale = math.lcm(*(abs(y2 - y1) for (x1, y1), (x2, y2) in edges if y1 != y2))
    for py in range(min(p[1] for p in points), max(p[1] for p in points) + 1):
        crossings = []
        for (x1, y1), (x2, y2) in edges:
            if min(y1, y2) <= py < max(y1, y2):
                rise = y2 - y1
                crossings.append((x1 * rise + (py - y1) * (x2 - x1)) * (scale // rise))
        crossings.sort()
        for i in range(0, len(crossings) - 1, 2):
            left, right = -(-crossings[i] // scale), crossings[i + 1] // scale
            run = slice(py * width + left, py * width + right + 1)
            if left <= right and pixels[run] != row[left:right + 1]:
                pixels[run] = row[left:right + 1]
                entry["dirty"] = True
    for start, end in edges:
        (px, py), (end_x, end_y) = sorted((start, end))
        dx, dy = abs(end_x - px), -abs(end_y - py)
        step_x = 1 if px < end_x else -1
        step_y = 1 if py < end_y else -1
        error = dx + dy
        while True:
            paint(px, py)
            if px == end_x and py == end_y:
                break
            twice = 2 * error
            if twice >= dy:
                error += dy
                px += step_x
            if twice <= dx:
                error += dx
                py += step_y


def value_pixel(world, canvas, column, down):
    entry = _canvas(_state(world), canvas)
    width, height = entry["size"]
    x = _whole(column, "The column", 0, width - 1)
    y = _whole(down, "The row", 0, height - 1)
    return Fraction(entry["pixels"][y * width + x])


def _shades(js, node):
    """The colors of the four shades: the palette's, when it names them."""
    if js is None:
        return tuple(color for _, color in SHADES)
    style = js.getComputedStyle(node)
    return tuple(str(style.getPropertyValue(f"--es-token-{name}-shade")).strip() or color
                 for name, color in SHADES)


def _show_canvas(state, binding):
    entry = _canvas(state, binding.thing)
    backend = state["backend"]
    shades = _shades(getattr(backend, "js", None), binding.node) if backend.browser and backend.remote_canvas is None else None
    if not entry["dirty"] and binding.shown.get("shades", shades) == shades:
        return
    binding.shown["shades"] = shades
    width, height = entry["size"]
    pixels = entry["pixels"]
    if backend.remote_canvas is not None:
        backend.remote_canvas(binding.thing.serial, binding.thing.name, width, height, bytes(pixels))
    elif backend.remote_page is not None:
        backend.remote_page.frame(binding.node, width, height, bytes(pixels))
    elif backend.browser:
        node = binding.node
        if binding.shown.get("canvas size") != (width, height):
            node.width, node.height = width, height
            binding.shown["canvas size"] = (width, height)
        context = node.getContext("2d")
        for y in range(height):
            x = 0
            while x < width:
                shade = pixels[y * width + x]
                end = x + 1
                while end < width and pixels[y * width + end] == shade:
                    end += 1
                context.fillStyle = shades[shade]
                context.fillRect(x, y, end - x, 1)
                x = end
    else:
        binding.node.setAttribute("width", width)
        binding.node.setAttribute("height", height)
    entry["dirty"] = False


def _rehearsed_memory(world):
    return _state(world).setdefault("rehearsed_memory", {})


def verb_remember(world, line, key):
    if world.offline and not world.hosted:
        _rehearsed_memory(world)[key] = line
    else:
        _state(world)["backend"].keep(key, line)


def verb_forget(world, key):
    if world.offline and not world.hosted:
        _rehearsed_memory(world)[str(key)] = None
    else:
        _state(world)["backend"].forget(str(key))


def value_memory(world, key):
    rehearsed = _state(world).get("rehearsed_memory", {})
    if key in rehearsed:
        return rehearsed[key]
    return _state(world)["backend"].kept(key)


def verb_title_the_page(world, wording):
    world.globals.vars["\0page:title"] = str(wording)


def verb_describe_the_page(world, wording):
    world.globals.vars["\0page:description"] = str(wording)


def verb_load_fonts(world, source):
    safe = web_style.validate_font_url(source)
    if not safe:
        raise EnglishError(
            "Only Google Fonts stylesheets (https://fonts.googleapis.com/css2?...) can be loaded.",
            stage="run",
            recoverable=True,
        )
    existing = world.globals.vars.get("\0page:font_urls") or ()
    if safe not in existing:
        world.globals.vars["\0page:font_urls"] = existing + (safe,)


def verb_open(world, dialog):
    from ..runtime import alive
    d = alive(dialog)
    d.marks.add("opened")


def verb_close(world, dialog):
    from ..runtime import alive
    d = alive(dialog)
    d.marks.discard("opened")


def verb_go(world, path):
    clean = _normalize_route(path)
    prev = world.globals.vars.get("\0page:route", "/")
    world.globals.vars["\0page:route"] = clean
    hist = world.globals.vars.get("\0page:history") or ("/",)
    if not hist or hist[-1] != clean:
        world.globals.vars["\0page:history"] = hist + (clean,)
    if clean != prev:
        for r in world.things.get("router", ()):
            if not r.removed:
                old = r.fields.get("path")
                r.fields["path"] = clean
                if world.indexes:
                    world.changed_field(r, "path", old)
                r.marks.add("changed")


def verb_go_back(world):
    hist = list(world.globals.vars.get("\0page:history") or ("/",))
    if len(hist) > 1:
        hist.pop()
        target = hist[-1]
        world.globals.vars["\0page:history"] = tuple(hist)
        world.globals.vars["\0page:route"] = target
        for r in world.things.get("router", ()):
            if not r.removed:
                old = r.fields.get("path")
                r.fields["path"] = target
                if world.indexes:
                    world.changed_field(r, "path", old)
                r.marks.add("changed")


def verb_download(world, content, filename):
    actions = world.globals.vars.get("\0page:actions") or ()
    world.globals.vars["\0page:actions"] = actions + (("download", (str(content), str(filename))),)


@contextmanager
def _refusals():
    """What stops a mounted program from starting is a problem its host can handle."""
    outermost = not _sandbox.active()
    try:
        yield
    except _sandbox.Stopped as stop:
        if not outermost:
            raise
        raise EnglishError(stop.message, stage="run", recoverable=True) from None
    except EnglishError as error:
        raise EnglishError(error.render(), stage="run", recoverable=True) from None
    except (NumberTooLong, MemoryError, OverflowError):
        raise EnglishError("The sandbox stopped this program: a value grew too large.",
                           stage="run", recoverable=True) from None


def _teardown_mount(state, serial):
    sub_world = state.setdefault("mounts", {}).pop(serial, None)
    if sub_world is None:
        return
    sub_world.ended = True
    if sub_world.strands is not None:
        sub_world.strands.close()
    sub_state = sub_world.libraries.get(NAME) or {}
    sub_backend = sub_state.get("backend")
    if sub_backend is not None:
        sub_backend.teardown()


def _clear_mount(state, serial):
    _teardown_mount(state, serial)
    state.setdefault("guarded_route_mounts", {}).pop(serial, None)
    binding = state.get("bound", {}).get(serial)
    if binding is None:
        return
    mount = binding.parts.get("body") or binding.node
    backend = state["backend"]
    if backend.browser:
        mount.textContent = ""
    else:
        for child in list(mount.children):
            mount.removeChild(child)


def begin_route_boundary(world, path):
    state = _state(world)
    normalized = _normalize_route(str(path))
    if state.get("guarded_route_path") == normalized:
        return
    for serial in tuple(state.get("guarded_route_mounts", ())):
        _clear_mount(state, serial)
    state["guarded_route_mounts"] = {}
    state["guarded_route_path"] = normalized


def _route_mount_scope_holder(world):
    strands = getattr(world, "strands", None)
    current = getattr(strands, "current", None) if strands is not None else None
    return current if current is not None else world


@contextmanager
def route_mount_scope(world, owner, allowed):
    holder = _route_mount_scope_holder(world)
    name = "_page_guarded_route_mount_scope"
    previous = getattr(holder, name, None)
    scope = (world, owner, allowed) if owner is not None else None
    setattr(holder, name, scope)
    try:
        yield
    finally:
        setattr(holder, name, previous)


def _invalidate_guarded_route_mounts(world, state):
    for serial, (_, allowed) in tuple(state.get("guarded_route_mounts", {}).items()):
        try:
            remains_allowed = allowed is None or bool(allowed(world))
        except Exception:
            remains_allowed = False
        if not remains_allowed:
            _clear_mount(state, serial)


def _mount_node_for(world, state, target):
    binding = state["bound"].get(target.serial)
    if binding is None:
        binding = _make(world, state, target)
        state["bound"][target.serial] = binding
    return binding.parts.get("body") or binding.node


def verb_clear_the_mount(world, target):
    from ..runtime import alive
    t = alive(target)
    state = _state(world)
    _clear_mount(state, t.serial)


def verb_mount(world, source, target):
    from .. import compile_source
    from ..runtime import alive
    holder = _route_mount_scope_holder(world)
    route_scope = getattr(holder, "_page_guarded_route_mount_scope", None)
    if route_scope is not None and route_scope[0] is world:
        allowed = route_scope[2]
        if allowed is not None and not allowed(world):
            return
    t = alive(target)
    depth = world.hosted + 1
    if depth > _sandbox.MOST_NESTING:
        raise EnglishError(f"A program is mounted inside a mounted program only {_sandbox.MOST_NESTING} deep.",
                           stage="run", recoverable=True)
    state = _state(world)
    with _refusals():
        with _sandbox.sealed(world.sandbox_shelf):
            program = compile_source(str(source), folder=_sandbox.shelf())
    _teardown_mount(state, t.serial)
    mount = _mount_node_for(world, state, t)
    _MOUNT_STACK.append((mount, state.setdefault("mount_memory", {}).setdefault(t.serial, {})))
    try:
        with _refusals():
            with _sandbox.sealed(world.sandbox_shelf):
                sub_world = program.run(out=lambda *_: None, ask=lambda *_: None, sandboxed=True, hosted=depth)
    finally:
        _MOUNT_STACK.pop()
    if sub_world.strands is not None and sub_world.strands.strands:
        sub_world.strands.wake_async()
    state.setdefault("mounts", {})[t.serial] = sub_world
    if route_scope is not None and route_scope[0] is world:
        state.setdefault("guarded_route_mounts", {})[t.serial] = (route_scope[1], route_scope[2])
    else:
        state.setdefault("guarded_route_mounts", {}).pop(t.serial, None)


def value_current_route(world):
    if "\0page:route" in world.globals.vars:
        return world.globals.vars["\0page:route"]
    return _state(world)["backend"].read_browser_route()


def value_current_theme(world):
    return world.globals.vars.get("\0page:theme", "system")


def register_palette(world, name, light_tokens, dark_tokens):
    state = _state(world)
    state["palettes"][name] = {"light": dict(light_tokens), "dark": dict(dark_tokens)}


def register_font(world, name, stack):
    state = _state(world)
    state["fonts"][name] = stack


def register_look(world, name, look_def):
    state = _state(world)
    state["looks"][name] = look_def


def use_palette(world, name):
    world.globals.vars["\0page:palette"] = name


def use_font(world, name):
    world.globals.vars["\0page:font"] = name


def use_theme(world, mode):
    world.globals.vars["\0page:theme"] = mode


def dress_kind(world, kind_name, look_name):
    prev = dict(world.globals.vars.get("\0page:kind_looks") or ())
    prev[kind_name] = look_name
    world.globals.vars["\0page:kind_looks"] = tuple(prev.items())


def dress_thing(world, thing, look_name):
    from ..runtime import alive
    t = alive(thing)
    old = t.fields.get("look")
    t.fields["look"] = look_name
    if world.indexes:
        world.changed_field(t, "look", old)
    t.fields["\0layers"] = ()


def layer_thing(world, thing, look_name):
    from ..runtime import alive
    t = alive(thing)
    existing = t.fields.get("\0layers") or ()
    if look_name not in existing:
        t.fields["\0layers"] = existing + (look_name,)


def strip_thing(world, thing, look_name):
    from ..runtime import alive
    t = alive(thing)
    existing = t.fields.get("\0layers") or ()
    if look_name in existing:
        t.fields["\0layers"] = tuple(item for item in existing if item != look_name)


def clear_look(world, thing):
    from ..runtime import alive
    t = alive(thing)
    old = t.fields.get("look")
    t.fields["look"] = None
    if world.indexes:
        world.changed_field(t, "look", old)
    t.fields["\0layers"] = ()


def apply_style(world, thing, pairs):
    from ..runtime import alive
    t = alive(thing)
    merged = dict(t.fields.get("\0style") or ())
    for prop, val in pairs:
        if prop in web_style.ALLOWED_INLINE_PROPS:
            merged[prop] = val
    t.fields["\0style"] = tuple(merged.items())


def apply_arrange(world, thing, pairs):
    from ..runtime import alive
    t = alive(thing)
    merged = dict(t.fields.get("\0arrange") or ())
    merged.pop("flex-wrap", None)
    for prop, val in pairs:
        if prop in web_style.ALLOWED_INLINE_PROPS:
            merged[prop] = val
    t.fields["\0arrange"] = tuple(merged.items())


def queue_focus(world, thing):
    from ..runtime import alive
    t = alive(thing)
    actions = world.globals.vars.get("\0page:actions") or ()
    world.globals.vars["\0page:actions"] = actions + (("focus", t.serial),)


def queue_scroll(world, thing):
    from ..runtime import alive
    t = alive(thing)
    actions = world.globals.vars.get("\0page:actions") or ()
    world.globals.vars["\0page:actions"] = actions + (("scroll", t.serial),)


def queue_scroll_top(world):
    actions = world.globals.vars.get("\0page:actions") or ()
    world.globals.vars["\0page:actions"] = actions + (("scroll_top", None),)


def queue_scroll_anchor(world, anchor):
    actions = world.globals.vars.get("\0page:actions") or ()
    world.globals.vars["\0page:actions"] = actions + (("scroll_anchor", str(anchor)),)


def queue_copy(world, text):
    actions = world.globals.vars.get("\0page:actions") or ()
    world.globals.vars["\0page:actions"] = actions + (("copy", str(text)),)


def active_palette_tokens(world):
    state = _state(world)
    active = world.globals.vars.get("\0page:palette")
    pal = (state.get("palettes") or {}).get(active)
    if not pal:
        return set()
    return set(pal["light"].keys()) | set(pal["dark"].keys())


def live(world):
    state = _state(world)
    state["live"] = True
    if not state.get("step_hooked"):
        state["step_hooked"] = True
        world.on_step.append(_settle)
    _settle(world)


def finish(world):
    state = world.libraries.get(NAME) or {}
    if state.get("remote_page") is not None:
        state["remote_page"].flush()
    elif state.get("live") and not state["backend"].browser and state["backend"].remote_canvas is None:
        world.out("")
        world.out("The page, as it stands (there is no browser here to show it):")
        for line in sketch(world).splitlines():
            world.out("  " + line)


def sketch(world):
    state = _state(world)
    lines = []

    def draw(binding, indent):
        thing = binding.thing
        if "hidden" in thing.marks or _omitted_in_tree(world, thing):
            return
        fields, marks, kind = thing.fields, thing.marks, binding.kind
        pad = "  " * indent
        if kind == "dialog" and "opened" not in marks:
            return
        if kind in ("panel", "header", "navigation", "sidebar", "article", "footer", "dialog", "expander"):
            if kind == "expander":
                mark = "v" if "opened" in marks else ">"
                lines.append(f"{pad}{mark} {fields.get('summary') or ''}")
                if "opened" not in marks:
                    return
            elif fields.get("title") is not None:
                lines.append(f"{pad}-- {fields['title']} --")
            row, inner = [], state["order"].get(thing.serial, [])
            for child in inner:
                if "hidden" in child.thing.marks or _omitted_in_tree(world, child.thing):
                    continue
                if child.kind == "note" and not child.thing.fields["wording"]:
                    continue
                if child.kind in ("field", "button", "note", "badge", "gauge", "picture", "link", "menu", "toggle", "checkbox", "slider"):
                    row.append(_inline(child.thing, child.kind) if child.kind != "menu" else _menu(state, child.thing))
                else:
                    if row:
                        lines.append(pad + "  ".join(row))
                        row = []
                    draw(child, indent + (1 if child.kind in ("panel", "header", "navigation", "sidebar", "article", "footer", "dialog", "expander") else 0))
            if row:
                lines.append(pad + "  ".join(row))
        elif kind == "heading":
            lvl = max(1, min(6, _as_whole(fields.get("level") or 1) or 1))
            lines.append(f"{pad}{'#' * lvl} {fields['wording']}")
        elif kind == "divider":
            lines.append(f"{pad}---")
        elif kind == "table":
            if fields.get("title") is not None:
                lines.append(f"{pad}-- {fields['title']} --")
            for row in state["order"].get(thing.serial, []):
                if "hidden" in row.thing.marks or _omitted_in_tree(world, row.thing):
                    continue
                words = row.thing.fields.get("words")
                cells = list(words) if words else [cell.thing.fields["wording"] for cell in state["order"].get(row.thing.serial, [])]
                lines.append(f"{pad}| " + " | ".join(cells) + " |")
                if "leading" in row.thing.marks:
                    lines.append(f"{pad}|" + "|".join("-" * (len(cell) + 2) for cell in cells) + "|")
        elif kind == "note" and not fields["wording"]:
            return
        elif kind == "card":
            star = "* " if "starred" in marks else ""
            tag = f"  #{fields['tag']}" if fields.get("tag") else ""
            lines.append(f"{pad}[{'x' if 'ticked' in marks else ' '}] {star}{fields['wording']}{tag}")
        elif kind == "menu":
            lines.append(pad + _menu(state, thing))
        elif kind == "code":
            lines.extend(pad + line for line in fields["wording"].splitlines() or [""])
        else:
            lines.append(pad + _inline(thing, kind))

    for binding in state["order"].get(ROOT, []):
        draw(binding, 0)
    return "\n".join(lines)


def _menu(state, thing):
    picked = [each.thing.fields["wording"] for each in state["order"].get(thing.serial, [])
              if "picked" in each.thing.marks]
    return "{" + (picked[0] if picked else f"({thing.fields.get('hint') or 'choose'})") + " v}"


def _inline(thing, kind=None):
    fields, kind = thing.fields, kind or thing.kind
    if kind == "canvas":
        return f"(canvas: {_plain(fields['width'])} by {_plain(fields['height'])})"
    if kind == "picture":
        return f"(picture: {fields.get('caption') or fields['source']})"
    if kind == "link":
        return f"{fields['wording']} -> {_safe(fields['target']) or '(nowhere)'}"
    if kind in ("field", "editor"):
        words = fields["wording"] or (f"({fields['hint']})" if fields.get("hint") else "")
        return f"[_{words}_]"
    if kind == "button":
        return f"<{fields['label']}>" if "chosen" in thing.marks else f"[{fields['label']}]"
    if kind == "badge":
        return f"({fields['wording']})"
    if kind in ("toggle", "checkbox"):
        mark = "x" if "checked" in thing.marks else " "
        return f"[{mark}] {fields['label']}"
    if kind == "slider":
        label = fields.get("label") or ""
        return f"{label}: {_plain(fields['level'])} ({_plain(fields['minimum'])}..{_plain(fields['maximum'])})"
    if kind == "gauge":
        filled = _share(thing) // 10
        return "|" + "=" * filled + "." * (10 - filled) + "|"
    return fields["wording"]


def element(world, thing_or_name):
    state = _state(world)
    for binding in state["bound"].values():
        thing = binding.thing
        if thing is thing_or_name or thing.name.lower() == str(thing_or_name).lower():
            return binding
    raise LookupError(f"nothing on the page is called {thing_or_name}")


def press(world, name):
    element(world, name).node.fire("click")


def type_in(world, name, words, enter=False):
    node = element(world, name).node
    node.value = words
    node.fire("input")
    if enter:
        node.fire("keydown", key="Enter")


def toggle(world, name, checked=True):
    box = element(world, name).parts["box"]
    box.checked = checked
    box.fire("change")


def slide(world, name, value):
    inp = element(world, name).parts["input"]
    inp.value = str(value)
    inp.fire("input")


def close_dialog(world, name):
    node = element(world, name).node
    node.open = False
    node.fire("close")


def toggle_expander(world, name, opened=True):
    node = element(world, name).node
    node.open = opened
    node.fire("toggle")


def navigate(world, path):
    clean = _normalize_route(path)
    def change():
        world.globals.vars["\0page:route"] = clean
        hist = world.globals.vars.get("\0page:history") or ("/",)
        if not hist or hist[-1] != clean:
            world.globals.vars["\0page:history"] = hist + (clean,)
        for r in world.things.get("router", ()):
            if not r.removed:
                r.fields["path"] = clean
                r.marks.add("changed")
    _act(world, change)


def generated_css(world):
    return getattr(_state(world)["backend"].document, "css", "")


def tick(world, name, ticked=True):
    box = element(world, name).parts["box"]
    box.checked = ticked
    box.fire("change")


def star(world, name):
    element(world, name).parts["star"].fire("click")


def reword(world, name, words):
    node = element(world, name).parts["words"]
    node.textContent = words
    node.fire("blur")


def pick(world, name):
    option = element(world, name)
    menu = option.thing.fields["menu"]
    node = element(world, menu).node
    node.value = str(option.thing.serial)
    node.fire("change")


def dismiss(world, name):
    element(world, name).parts["cross"].fire("click")


def _keyboard(world, thing_or_name):
    for kb in world.things.get("keyboard", ()):
        if not kb.removed and (kb is thing_or_name or kb.name.lower() == str(thing_or_name).lower()):
            return kb
    raise LookupError(f"no keyboard is called {thing_or_name}")


def _fire_key_down(world, kb, key):
    def change():
        kb.fields["key"] = key
        kb.fields["held"] = key
        kb.marks.add("pressed")
    _act(world, change)


def press_key(world, name, key, *, typing=False, alt=False, ctrl=False, meta=False, shift=False, repeat=False):
    if repeat:
        return
    kb = _keyboard(world, name)
    matched = _match_key_chord(kb.fields["keys"], key, ctrl=ctrl, meta=meta, alt=alt, shift=shift)
    if matched is None:
        return
    if typing and matched not in kb.fields["typing keys"] and not (ctrl or meta or alt):
        return
    _fire_key_down(world, kb, matched)


def release_key(world, name, key):
    kb = _keyboard(world, name)
    if key not in kb.fields["keys"]:
        return

    def change():
        kb.fields["key"] = key
        if kb.fields["held"] == key:
            kb.fields["held"] = ""
        kb.marks.add("released")
    _act(world, change)


def blur_keys(world):
    def change():
        for kb in world.things.get("keyboard", ()):
            if not kb.removed:
                kb.fields["held"] = ""
    _act(world, change)
