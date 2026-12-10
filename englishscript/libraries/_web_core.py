import http.client
import ipaddress
import json
import re
import socket
import time
from fractions import Fraction
from urllib.parse import quote, urljoin, urlsplit

try:
    import ssl
except ImportError:
    ssl = None

from ..lexer import EnglishError
from ..runtime import Thing, read_reply


LIMIT = 1024 * 1024


def problem(kind, message):
    return EnglishError(message, stage="run", recoverable=True, problem=kind)


def bad(message="The reply could not be read."):
    return problem("bad reply", message)


def normalize_key(name):
    return "".join(ch.lower() for ch in name if ch.isalnum())


def _renames(renames, kind):
    return (renames or {}).get(kind, {})


def check_kind_keys(kind_word, prop_names, renames=None):
    names = _renames(renames, kind_word)
    props = list(prop_names)
    for index, name in enumerate(props):
        for other in props[index + 1:]:
            first, second = names.get(name), names.get(other)
            conflict = (first == second if first is not None and second is not None else
                        normalize_key(first if first is not None else name) == normalize_key(second if second is not None else other))
            if conflict:
                raise EnglishError(f'The properties "{name}" and "{other}" of {kind_word} cannot be told apart on the web.')


def _shape(spec):
    if isinstance(spec, dict):
        return spec
    if spec.endswith(", if any"):
        return {"type": spec[:-8].strip(), "optional": True}
    return {"type": spec}


def _list_type(spec):
    shape = _shape(spec)
    name = shape["type"]
    if name == "list":
        return shape.get("items", shape.get("of"))
    if name.startswith("list of "):
        return name[8:]
    return None


def _kind_info(kinds, name):
    info = kinds[name]
    if isinstance(info, dict):
        return info.get("fields", info.get("properties", {})), info.get("starts", {})
    return info.fields, info.starts


def _decimal(value):
    value = Fraction(value)
    denominator = value.denominator
    twos = fives = 0
    while denominator % 2 == 0:
        denominator //= 2
        twos += 1
    while denominator % 5 == 0:
        denominator //= 5
        fives += 1
    if denominator != 1:
        raise bad("The number cannot be written exactly as a decimal.")
    places = max(twos, fives)
    scaled = abs(value.numerator) * 2 ** (places - twos) * 5 ** (places - fives)
    digits = str(scaled).rjust(places + 1, "0")
    result = digits if not places else digits[:-places] + "." + digits[-places:]
    return ("-" if value < 0 else "") + result


def serialize_value(value, type_spec, kinds_info, renames=None):
    if _shape(type_spec)["type"] == "text":
        return value.encode("utf-8"), "text/plain; charset=utf-8"
    active = set()

    def write(item, spec):
        if item is None:
            return "null"
        shape = _shape(spec)
        name = shape["type"]
        element = _list_type(spec)
        if element is not None or name in kinds_info:
            identity = id(item)
            if identity in active:
                raise bad("A thing that leads back to itself cannot be sent.")
            active.add(identity)
            try:
                if element is not None:
                    return "[" + ",".join(write(part, element) for part in item) + "]"
                fields, _ = _kind_info(kinds_info, name)
                names = _renames(renames, name)
                return "{" + ",".join(
                    json.dumps(names.get(key, "_".join(key.split())), ensure_ascii=False)
                    + ":" + write(item.field(key) if hasattr(item, "field") else item.fields[key], field)
                    for key, field in fields.items()
                ) + "}"
            finally:
                active.remove(identity)
        if name in ("number", "money"):
            return _decimal(item)
        if name == "percent":
            item = _decimal(Fraction(item) * 100) + "%"
        elif shape.get("pattern") and hasattr(item, "text"):
            item = item.text
        return json.dumps(item, ensure_ascii=False, allow_nan=False, separators=(",", ":"))

    return write(value, type_spec).encode("utf-8"), "application/json; charset=utf-8"


class _JsonNumber(str):
    pass


def _number(value):
    if not re.fullmatch(r"-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?", value):
        raise bad()
    mantissa, _, exponent = value.lower().partition("e")
    if sum(ch.isdigit() for ch in mantissa) > 30 or (exponent and abs(int(exponent)) > 30):
        raise bad("A number in the reply is too large.")
    return Fraction(value)


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise bad(f'The reply repeats the key "{key}".')
        result[key] = value
    return result


def decode_reply(body_bytes, content_type, type_spec, kinds_info, renames=None, build_thing=None):
    if len(body_bytes) > LIMIT:
        raise bad("The reply is too large.")
    try:
        text = body_bytes.decode("utf-8")
    except UnicodeDecodeError:
        raise bad() from None
    media = (content_type or "").split(";", 1)[0].strip().lower()
    is_json = media == "application/json" or media.endswith("+json")
    element = _list_type(type_spec)
    top_kind = _shape(element if element is not None else type_spec)["type"] in kinds_info
    if top_kind and not is_json:
        raise bad("A reply containing things must be JSON.")
    if is_json and (element is not None or top_kind):
        try:
            source = json.loads(text, parse_int=_JsonNumber, parse_float=_JsonNumber,
                                parse_constant=lambda value: (_ for _ in ()).throw(bad()), object_pairs_hook=_pairs)
        except (ValueError, RecursionError):
            raise bad() from None
    elif element is not None:
        source = text.splitlines()
    else:
        source = text
    def inspect(value, depth=0):
        if depth > 16:
            raise bad("The reply is nested too deeply.")
        if isinstance(value, _JsonNumber):
            _number(value)
        elif isinstance(value, dict):
            for item in value.values():
                inspect(item, depth + 1)
        elif isinstance(value, list):
            for item in value:
                inspect(item, depth + 1)

    if is_json and (element is not None or top_kind):
        inspect(source)
    count = 0

    def read(value, spec, depth=0, from_json=False):
        nonlocal count
        if depth > 16:
            raise bad("The reply is nested too deeply.")
        shape = _shape(spec)
        name = shape["type"]
        if value is None:
            if shape.get("optional"):
                return None
            raise bad()
        item_type = _list_type(spec)
        if item_type is not None:
            if not isinstance(value, list):
                raise bad()
            return tuple(read(item, item_type, depth + 1, from_json) for item in value)
        if name in kinds_info:
            if not isinstance(value, dict):
                raise bad()
            count += 1
            if count > 10000:
                raise bad("The reply contains too many things.")
            fields, starts = _kind_info(kinds_info, name)
            names = _renames(renames, name)
            selected = {}
            for key, item in value.items():
                for prop in fields:
                    target = names.get(prop)
                    if key == target if target is not None else normalize_key(key) == normalize_key(prop):
                        if prop in selected:
                            raise bad(f'The reply has more than one key for "{prop}".')
                        selected[prop] = item
            result = {}
            for prop, field in fields.items():
                item = selected.get(prop)
                if item is None:
                    if _shape(field).get("optional"):
                        result[prop] = None
                    elif prop in starts:
                        result[prop] = starts[prop]
                    elif _list_type(field) is not None:
                        result[prop] = ()
                    else:
                        raise bad(f'The reply is missing "{names.get(prop, prop)}".')
                else:
                    result[prop] = read(item, field, depth + 1, True)
            return _PendingThing(name, result)
        if name == "text":
            if type(value) is not str:
                raise bad()
            result = value if from_json else value.rstrip("\r\n")
        elif name in ("number", "money"):
            if from_json:
                if not isinstance(value, _JsonNumber):
                    raise bad()
                result = _number(value)
            else:
                if type(value) is not str:
                    raise bad()
                result = read_reply(value, name)
        elif name == "yes or no":
            if from_json:
                if type(value) is not bool:
                    raise bad()
                result = value
            else:
                if type(value) is not str:
                    raise bad()
                result = read_reply(value, name)
        elif name == "choice" or shape.get("choices"):
            if type(value) is not str:
                raise bad()
            result = next((choice for choice in shape.get("choices", ()) if choice.lower() == value.strip().lower()), None)
        else:
            if type(value) is not str:
                raise bad()
            result = read_reply(value, name)
        if result is None:
            raise bad()
        pattern = shape.get("pattern")
        if pattern:
            matched = pattern(result) if callable(pattern) else re.fullmatch(pattern, result)
            if not matched:
                raise bad()
            if callable(pattern) and matched is not True:
                result = matched
        return result

    checked = read(source, type_spec, from_json=is_json and (element is not None or top_kind))

    def make(value):
        if isinstance(value, _PendingThing):
            fields = {key: make(item) for key, item in value.fields.items()}
            if build_thing is None:
                return Thing(value.kind, None, fields)
            try:
                return build_thing(value.kind, fields)
            except EnglishError:
                raise bad("A thing in the reply breaks a rule.") from None
        if isinstance(value, tuple):
            return tuple(make(item) for item in value)
        return value

    return make(checked)


class _PendingThing:
    def __init__(self, kind, fields):
        self.kind = kind
        self.fields = fields


def build_address(parts):
    return "".join(quote(text, safe="-._~") if fill and index else text for index, (fill, text) in enumerate(parts))


class WebPolicy:
    def __init__(self, allow_public=False, allowed_hosts=(), keys=None):
        self.allow_public = allow_public
        self.allowed_hosts = tuple(host.lower().strip("[]").rstrip(".") for host in allowed_hosts)
        self.keys = {host.lower().strip("[]").rstrip("."): value for host, value in (keys or {}).items()}


def validate_address(url, policy):
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in url) or "\\" in url:
        raise problem("failed request", "The address has a character an address cannot have.")
    try:
        parsed = urlsplit(url)
        host, port = parsed.hostname, parsed.port
    except ValueError:
        raise problem("failed request", "The address is not well-formed.") from None
    if not host or parsed.username is not None or parsed.password is not None or parsed.scheme not in ("http", "https"):
        raise problem("failed request", "The address is not well-formed.")
    if parsed.scheme == "http" and (host not in ("localhost", "127.0.0.1", "::1") or host not in policy.allowed_hosts):
        raise problem("no web", "The web is not open to this program.")
    return parsed


def _numeric_host(name):
    pieces = name.split(".")
    if len(pieces) > 4 or not all(re.fullmatch(r"(?:0[xX][0-9a-fA-F]+|[0-9]+)", part) for part in pieces):
        return name
    try:
        values = [int(part, 16 if part.lower().startswith("0x") else 8 if len(part) > 1 and part.startswith("0") else 10) for part in pieces]
        if any(value > 255 for value in values[:-1]) or values[-1] >= 256 ** (5 - len(values)):
            return name
        number = sum(value << (8 * (3 - index)) for index, value in enumerate(values[:-1])) + values[-1]
        return str(ipaddress.IPv4Address(number))
    except ValueError:
        return name


def resolve_and_check(host, port, policy):
    if not policy.allow_public and not policy.allowed_hosts:
        raise problem("no web", "The web is not open to this program.")
    name = host.lower().strip("[]").rstrip(".")
    try:
        addresses = socket.getaddrinfo(_numeric_host(name), port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise problem("failed request", f"{name} did not answer.") from None
    for family, _, _, _, address in addresses:
        ip = ipaddress.ip_address(address[0].split("%")[0])
        canonical = str(ip.ipv4_mapped or ip) if isinstance(ip, ipaddress.IPv6Address) else str(ip)
        if name in policy.allowed_hosts or canonical in policy.allowed_hosts or (policy.allow_public and (ip.ipv4_mapped or ip).is_global if isinstance(ip, ipaddress.IPv6Address) else policy.allow_public and ip.is_global):
            return address[0], port, family
    raise problem("no web", "The web is not open to this program.")


if ssl is not None and hasattr(http.client, "HTTPSConnection"):
    class _PinnedHTTPS(http.client.HTTPSConnection):
        def __init__(self, host, port, ip, timeout):
            super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
            self.ip = ip

        def connect(self):
            raw = socket.create_connection((self.ip, self.port), self.timeout)
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
else:
    _PinnedHTTPS = None


def http_request(method, url, body=None, content_type=None, policy=None, timeout=30.0):
    policy = policy or WebPolicy()
    deadline = time.monotonic() + timeout
    original_host = None
    for hop in range(4):
        parsed = validate_address(url, policy)
        host = parsed.hostname.lower()
        if original_host is None:
            original_host = host
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise problem("timeout", "The request took too long.")
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        ip, _, _ = resolve_and_check(host, port, policy)
        connection = (_PinnedHTTPS(host, port, ip, remaining) if parsed.scheme == "https" else
                      http.client.HTTPConnection(ip, port, timeout=remaining))
        host_header = f"[{host}]" if ":" in host else host
        if port != (443 if parsed.scheme == "https" else 80):
            host_header += f":{port}"
        headers = {"Host": host_header}
        if content_type:
            headers["Content-Type"] = content_type
        if host == original_host and host in policy.keys:
            headers["Authorization"] = "Bearer " + policy.keys[host]
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            status = response.status
            location = response.getheader("Location")
            reply_type = response.getheader("Content-Type", "")
            data = response.read(LIMIT + 1)
        except (TimeoutError, socket.timeout):
            raise problem("timeout", "The request took too long.") from None
        except (OSError, http.client.HTTPException, ValueError):
            raise problem("failed request", f"{host} did not answer.") from None
        finally:
            connection.close()
        if status in (301, 302, 303, 307, 308):
            if not location or hop == 3:
                raise problem("failed request", f"{host} did not answer.")
            destination = urljoin(url, location)
            target = validate_address(destination, policy)
            if method.upper() == "POST" and target.hostname.lower() != host:
                raise problem("failed request", f"{host} did not answer.")
            url = destination
            continue
        if status in (404, 410):
            raise problem("missing page", f"There is nothing at {url}.")
        if status in (401, 403):
            raise problem("refused request", f"{host} refused the request (HTTP {status}).")
        if not 200 <= status < 300:
            raise problem("failed request", f"{host} answered HTTP {status}.")
        if len(data) > LIMIT:
            raise bad("The reply is too large.")
        return status, reply_type, data
    raise problem("failed request", "The request did not answer.")


class WebTranscript:
    def __init__(self, entries=()):
        self.entries = list(entries)

    def record(self, method, address, sent=None, status=None, json=False, body=None, problem=None, at=0):
        entry = dict(method=method, address=address, sent=sent, status=status, json=json, body=body, problem=problem, at=at)
        self.entries.append(entry)
        return entry

    def replay(self, method, address, sent=None):
        for entry in self.entries:
            if (entry["method"], entry["address"], entry.get("sent")) == (method, address, sent):
                return entry.copy()
        raise problem("no web", "The web is not open to this program.")
