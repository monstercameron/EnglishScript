TEXT_SINK_FIELDS = frozenset({"wording", "label", "hint", "caption", "title", "summary"})
CONTAINER_FIELDS = {"row": "table", "cell": "row", "option": "menu"}
UNKNOWN_PANEL = object()
NO_PAGE_SOURCE = object()


def _parents(kind, kinds=None):
    seen = set()
    current = kind
    while current is not None:
        key = getattr(current, "name", None) or _kind_word(current)
        if key in seen:
            return
        seen.add(key)
        yield current
        parent = getattr(current, "parent", None)
        if parent is None:
            return
        current = kinds.get(parent) if kinds is not None and parent in kinds else parent


def _is_from_page(kind):
    unit = getattr(kind, "unit", None)
    return getattr(unit, "kind", None) == "library" and getattr(unit, "name", None) == "page"


def is_page_kind(kind, kinds=None):
    return any(map(_is_from_page, _parents(kind, kinds)))


def is_page_text_sink(kind, field, kinds=None):
    """Whether the page shows this property. A property that a program adds to a kind of its own isn't shown."""
    return field in TEXT_SINK_FIELDS and any(
        _is_from_page(candidate) and field in getattr(candidate, "fields", TEXT_SINK_FIELDS)
        for candidate in _parents(kind, kinds))


def is_confidential_panel_kind(kind, kinds=None):
    return is_page_kind(kind, kinds) and any(
        _kind_word(candidate) == "confidential panel" for candidate in _parents(kind, kinds)
    )


def is_confidential_panel_thing(world, thing):
    return world.is_kind(thing, "confidential panel")


def is_confidential_panel(kind, kinds=None):
    return is_confidential_panel_kind(kind, kinds)


def container_field(kind):
    return CONTAINER_FIELDS.get(_kind_word(kind), "panel")


def protected_source(expr):
    if expr is None or not getattr(expr, "protected", False):
        return None
    return getattr(expr, "protected_from", None) or getattr(expr, "text", None) or "private data"


def public_sink_error(kind, field, expr, element=None, in_confidential_panel=False, kinds=None):
    source = protected_source(expr)
    if source is None or in_confidential_panel or is_confidential_panel_kind(kind, kinds) or not is_page_text_sink(kind, field, kinds):
        return None
    name = element or f'this {getattr(kind, "word", "page element")}'
    return f"{name}'s {field} is a sink in a public panel, so it cannot show {source}."


class PagePrivacyGraph:
    def __init__(self, kinds=None):
        self.elements = {}
        self.kinds = kinds
        self._potentially_sensitive = False
        self._pending_copies = []
        self.aliases = {}

    def is_confidential_element(self, key):
        return self._inside_confidential(key)

    def is_confidential_panel_ref(self, panel):
        return panel is not UNKNOWN_PANEL and self._confidential(panel)

    @property
    def potentially_sensitive(self):
        return self._potentially_sensitive

    def note_kind(self, kind, authored_declaration=True):
        unit = getattr(kind, "unit", None)
        library_builtin = getattr(unit, "kind", None) == "library" and getattr(unit, "name", None) == "page"
        if is_confidential_panel_kind(kind, self.kinds) and (not authored_declaration or not library_builtin):
            self._potentially_sensitive = True

    def register(self, key, kind, panel=None, panel_known=True):
        self.note_kind(kind, authored_declaration=False)
        self.elements[key] = {
            "kind": kind,
            "panel": panel if panel_known else UNKNOWN_PANEL,
            "protected": {},
        }

    def _confidential(self, panel):
        seen = set()
        while panel is not None and panel is not UNKNOWN_PANEL:
            if panel in seen:
                return False
            seen.add(panel)
            parent = self.elements.get(panel)
            if parent is None:
                return False
            if is_confidential_panel_kind(parent["kind"], self.kinds):
                return True
            panel = parent["panel"]
        return False

    def _inside_confidential(self, key):
        if key not in self.elements:
            return False
        element = self.elements[key]
        if is_confidential_panel_kind(element["kind"], self.kinds):
            return True
        panel = element["panel"]
        return panel is not UNKNOWN_PANEL and self._confidential(panel)

    def _has_protected_descendant(self, key):
        pending, seen = [key], set()
        while pending:
            parent = pending.pop()
            if parent in seen:
                continue
            seen.add(parent)
            element = self.elements.get(parent)
            if element is not None and element["protected"]:
                return True
            pending.extend(
                child for child, candidate in self.elements.items()
                if candidate["panel"] == parent
            )
        return False

    def has_protected_subtree(self, key):
        return self._inside_confidential(key) or self._has_protected_descendant(key)

    def disclose(self, key, kind, field, expr, element=None, line=None):
        if not is_page_text_sink(kind, field, self.kinds):
            return None
        source = protected_source(expr)
        if source is None:
            source_ref = self.source_reference(getattr(expr, "key", None))
            if source_ref is None:
                return None
            if source_ref is UNKNOWN_PANEL:
                self._pending_copies.append((key, kind, field, UNKNOWN_PANEL, field, element, getattr(expr, "text", None), line))
                return None
            source_key, source_field = source_ref
            if source_key == key and source_field == field:
                return None
            self._pending_copies.append((key, kind, field, source_key, source_field, element, getattr(expr, "text", None), line))
            return None
        self._potentially_sensitive = True
        current = self.elements.get(key)
        if current is not None:
            current["protected"][field] = source
        return public_sink_error(
            kind, field, expr, element,
            in_confidential_panel=self._inside_confidential(key),
            kinds=self.kinds,
        )

    @staticmethod
    def _source_reference(key):
        if not isinstance(key, tuple):
            return None
        if len(key) == 2 and key[0] == "thing":
            return ("thing", key[1])
        if len(key) == 3 and key[0] == "field":
            owner, field = key[1], key[2]
            if isinstance(owner, tuple) and len(owner) == 2 and owner[0] == "thing":
                return owner[1], field
        return None

    def source_reference(self, key):
        reference = self._source_reference(key)
        if reference is not None:
            return reference
        if isinstance(key, tuple) and len(key) == 3 and key[0] == "field":
            owner, field = key[1], key[2]
            alias = self.aliases.get(owner)
            if isinstance(alias, tuple) and len(alias) == 2 and alias[0] == "thing":
                return alias[1], field
            if alias is UNKNOWN_PANEL:
                return UNKNOWN_PANEL
            if alias is NO_PAGE_SOURCE:
                return None
        alias = self.aliases.get(key)
        if isinstance(alias, tuple) and len(alias) == 2:
            return alias
        return UNKNOWN_PANEL if alias is UNKNOWN_PANEL else None

    def record_alias(self, alias_key, expr, conditional=False):
        if conditional:
            self.aliases[alias_key] = UNKNOWN_PANEL
            return
        expr_key = getattr(expr, "key", None)
        ref = self._source_reference(expr_key)
        if ref is None and isinstance(expr_key, tuple) and len(expr_key) == 2 and expr_key[0] == "var":
            ref = self.source_reference(expr_key)
        if isinstance(ref, tuple) and len(ref) == 2 and ref[0] == "thing":
            self.aliases[alias_key] = ref
            return
        if ref is not None:
            self.aliases[alias_key] = ref
        elif protected_source(expr) is not None:
            self.aliases[alias_key] = protected_source(expr)
            self._potentially_sensitive = True
        else:
            # Keep ambiguity only when the expression could actually carry
            # page identity or page text. Most scalar expressions (including
            # ordinary prose) have no stable key and must not become tainted
            # merely because some unrelated confidential panel exists.
            page_reference = (
                isinstance(expr_key, tuple)
                and len(expr_key) == 3
                and expr_key[0] == "field"
            )
            variable_reference = (
                isinstance(expr_key, tuple)
                and len(expr_key) == 2
                and expr_key[0] == "var"
            )
            if page_reference or variable_reference or is_page_kind(getattr(expr, "type", None), self.kinds):
                self.aliases[alias_key] = UNKNOWN_PANEL
            else:
                self.aliases[alias_key] = NO_PAGE_SOURCE

    def source_protection(self, key, field=None):
        if isinstance(key, tuple) and len(key) == 3 and key[0] == "field":
            key, field = key[1], key[2]
        if not isinstance(key, tuple) or len(key) != 2 or key[0] != "thing":
            alias = self.aliases.get(key, None)
            if alias is NO_PAGE_SOURCE:
                return None
            if isinstance(alias, tuple) and len(alias) == 2:
                if alias[0] == "thing":
                    return self.source_protection(("thing", alias[1]), field)
                return self.source_protection(("thing", alias[0]), alias[1])
            if alias is UNKNOWN_PANEL:
                return UNKNOWN_PANEL if self.potentially_sensitive else None
            if isinstance(alias, str):
                return alias
            return UNKNOWN_PANEL if self.potentially_sensitive else None
        element = self.elements.get(key[1])
        if element is None or not is_page_text_sink(element["kind"], field, self.kinds):
            return UNKNOWN_PANEL if self.potentially_sensitive else None
        if field in element["protected"]:
            return element["protected"][field]
        if self._inside_confidential(key[1]):
            return f'confidential {field} of "{key[1]}"'
        return None

    def audit_findings(self):
        findings = []
        for dest_key, kind, field, source_key, source_field, element, source_text, line in self._pending_copies:
            source = (UNKNOWN_PANEL if source_key is UNKNOWN_PANEL else
                      self.source_protection(("thing", source_key), source_field))
            if source is None:
                continue
            if source is UNKNOWN_PANEL:
                source = "page text whose privacy cannot be established"
            if source_text:
                source = f"{source} (copied as {source_text})"
            expr = type("ProtectedPageText", (), {
                "protected": True,
                "protected_from": source,
                "text": source,
            })()
            message = public_sink_error(
                kind, field, expr, element,
                in_confidential_panel=self._inside_confidential(dest_key),
                kinds=self.kinds,
            )
            if message:
                findings.append((message, line))
        return tuple(findings)

    def audit(self):
        return tuple(message for message, _line in self.audit_findings())

    def reparent(self, key, panel, panel_known=True, element=None):
        current = self.elements.get(key)
        if current is None:
            if not self.potentially_sensitive:
                return None
            return "The page element's panel is unknown, so I can't tell whether private wording could be shown publicly."
        destination = panel if panel_known else UNKNOWN_PANEL
        if self.has_protected_subtree(key) and (
            destination is UNKNOWN_PANEL or not self._confidential(destination)
        ):
            return (f'"{element or key}" holds confidential text and cannot be moved to a public or unknown panel.')
        current["panel"] = destination
        return None


def _kind_word(kind):
    return getattr(kind, "word", kind if isinstance(kind, str) else "")


def is_omitted(thing):
    return "omitted" in getattr(thing, "marks", ())
