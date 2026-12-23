from __future__ import annotations

import base64
import json

from .lexer import EnglishError
from .runtime import ImageState


def _problem(message):
    return EnglishError(message, stage="run", recoverable=True, teach="model_fault")


def _field(value, name, default=None):
    return value.get(name, default) if isinstance(value, dict) else getattr(value, name, default)


def _history_compatible_schema(schema):
    if not isinstance(schema, dict):
        return schema
    kind = schema.get("type")
    if kind == "number":
        return {"anyOf": [{"type": "number"}, {"type": "string"}],
                "description": "A number, or its exact decimal text"}
    if kind == "boolean":
        return {"anyOf": [{"type": "boolean"}, {"type": "string", "enum": ["yes", "no"]}]}
    result = {}
    for key, value in schema.items():
        if key == "oneOf":
            result["anyOf"] = [_history_compatible_schema(item) for item in value]
        elif key == "anyOf":
            result[key] = [_history_compatible_schema(item) for item in value]
        elif key == "properties" and isinstance(value, dict):
            result[key] = {name: _history_compatible_schema(item) for name, item in value.items()}
        elif key == "$defs" and isinstance(value, dict):
            result[key] = {name: _history_compatible_schema(item) for name, item in value.items()}
        elif key == "items":
            result[key] = _history_compatible_schema(value)
        elif key == "additionalProperties" and isinstance(value, dict):
            result[key] = _history_compatible_schema(value)
        else:
            result[key] = value
    return result


def _shape_schema(shape):
    kind = shape.get("type")
    if kind == "text":
        schema = {"type": "string"}
        if shape.get("pattern"):
            schema["description"] = "Text matching " + str(shape["pattern"])
    elif kind == "number":
        schema = {"type": "number"}
    elif kind == "money":
        schema = {"anyOf": [{"type": "number"}, {"type": "string"}],
                  "description": "An amount of money, as a number or exact text such as $12.50"}
    elif kind == "yes or no":
        schema = {"type": "string", "enum": ["yes", "no"]}
    elif kind == "percent":
        schema = {"type": "string", "description": "A percentage such as 12.5%"}
    elif kind == "choice":
        schema = {"type": "string", "enum": list(shape.get("choices") or [])}
    elif kind == "list":
        schema = {"type": "array", "items": _shape_schema({"type": shape.get("items") or "text"})}
    elif kind == "json":
        schema = dict(shape.get("schema") or {})
    else:
        schema = {"type": "string"}
    if shape.get("optional"):
        schema = {"anyOf": [schema, {"type": "null"}]}
    return schema


def _strict_openai_schema(schema):
    if not isinstance(schema, dict):
        raise _problem("A JSON tool parameter has a malformed schema.")
    result = {}
    if "allOf" in schema:
        raise _problem("OpenAI strict tools do not support allOf JSON schemas.")
    if "patternProperties" in schema:
        raise _problem("OpenAI strict tools do not support pattern-based JSON object properties.")
    for key in ("$ref", "$defs", "type", "enum", "description", "format"):
        if key not in schema:
            continue
        value = schema[key]
        if key == "$defs":
            if not isinstance(value, dict):
                raise _problem("A JSON tool parameter has malformed definitions.")
            result[key] = {name: _strict_openai_schema(definition) for name, definition in value.items()}
        elif key == "format":
            if value not in ("date-time", "time", "date", "duration", "email", "hostname", "ipv4", "ipv6", "uuid"):
                continue
            result[key] = value
        else:
            result[key] = value
    if "const" in schema:
        result["enum"] = [schema["const"]]
    if "properties" in schema:
        properties = schema["properties"]
        if not isinstance(properties, dict):
            raise _problem("A JSON tool parameter has malformed object properties.")
        result["properties"] = {name: _strict_openai_schema(value) for name, value in properties.items()}
        result["required"] = list(properties)
        if schema.get("additionalProperties") not in (None, False):
            raise _problem("OpenAI strict tools cannot accept open-ended JSON object properties.")
        result["additionalProperties"] = False
    elif schema.get("type") == "object":
        if schema.get("additionalProperties") not in (None, False):
            raise _problem("OpenAI strict tools cannot accept open-ended JSON object properties.")
        result["properties"] = {}
        result["required"] = []
        result["additionalProperties"] = False
    elif schema.get("additionalProperties") not in (None, False):
        raise _problem("OpenAI strict tools cannot accept open-ended JSON object properties.")
    if "items" in schema:
        result["items"] = _strict_openai_schema(schema["items"])
    if "anyOf" in schema or "oneOf" in schema:
        variants = schema.get("anyOf", schema.get("oneOf"))
        if not isinstance(variants, list) or not variants:
            raise _problem("A JSON tool parameter has malformed variants.")
        result["anyOf"] = [_strict_openai_schema(variant) for variant in variants]
    return result


def _tool_catalog(shape, *, strict=False):
    source = shape.get("tools")
    if not isinstance(source, list) or not source:
        raise _problem("The tool request did not contain a tool list.")
    catalog = []
    names = set()
    for index, spec in enumerate(source, 1):
        if not isinstance(spec, dict) or not isinstance(spec.get("name"), str) or not isinstance(spec.get("params"), list):
            raise _problem("The tool request contained a malformed tool definition.")
        name = spec["name"]
        if not name or name in names:
            raise _problem("The tool request contained duplicate or empty tool names.")
        names.add(name)
        wire_name = f"englishscript_tool_{index}"
        properties = {}
        required = []
        for param in spec["params"]:
            if not isinstance(param, dict) or not isinstance(param.get("name"), str) or not isinstance(param.get("shape"), dict):
                raise _problem(f'The tool "{name}" has a malformed parameter definition.')
            pname = param["name"]
            if not pname or pname in properties:
                raise _problem(f'The tool "{name}" has duplicate or empty parameter names.')
            schema = _history_compatible_schema(_shape_schema(param["shape"]))
            properties[pname] = _strict_openai_schema(schema) if strict else schema
            required.append(pname)
        parameters = {"type": "object", "properties": properties, "required": required,
                      "additionalProperties": False}
        catalog.append({"name": name, "wire_name": wire_name, "parameters": parameters,
                        "param_names": tuple(required)})
    return catalog


def _request_text(question, complaint):
    parts = [str(question)]
    if complaint:
        parts.append("The previous reply could not be used. " + str(complaint))
    return "\n\n".join(parts)


def _claude_user_content(question, state, shape, complaint):
    text = _request_text(question, complaint) + "\n\n" + _reply_instructions(shape)
    if isinstance(state, ImageState):
        return [{"type": "text", "text": text + "\n\nSubject: " + state.name}, {
            "type": "image", "source": {"type": "base64", "media_type": "image/" + state.format,
                                             "data": base64.b64encode(state.data).decode("ascii")},
        }]
    if state is not None:
        text += "\n\nSubject:\n" + str(state)
    return text


def _openai_user_content(question, state, shape, complaint):
    text = _request_text(question, complaint) + "\n\n" + _reply_instructions(shape)
    content = [{"type": "input_text", "text": text}]
    if isinstance(state, ImageState):
        data = base64.b64encode(state.data).decode("ascii")
        content.append({"type": "input_text", "text": "Subject: " + state.name})
        content.append({"type": "input_image", "image_url": f"data:image/{state.format};base64,{data}"})
    elif state is not None:
        content.append({"type": "input_text", "text": "Subject:\n" + str(state)})
    return content


def _reply_instructions(shape):
    kind = shape.get("type")
    if kind == "choice":
        wanted = "exactly one of: " + ", ".join(map(str, shape.get("choices") or []))
    elif kind == "list":
        wanted = "a list of " + str(shape.get("items") or "text") + " values"
    elif kind == "json":
        wanted = "JSON matching " + json.dumps(shape.get("schema") or {}, ensure_ascii=False)
    elif kind == "yes or no":
        wanted = "yes or no"
    elif str(kind).startswith("interval of "):
        wanted = "a range from lowest to highest, written like 5 to 8"
    else:
        wanted = str(kind or "text")
    if shape.get("pattern"):
        wanted += " matching " + str(shape["pattern"])
    if shape.get("optional"):
        wanted += ", or nothing"
    return "The final reply must be " + wanted + "."


def _history_records(shape, catalog):
    records = shape.get("tool_history") or []
    if not isinstance(records, list):
        raise _problem("The tool history was malformed.")
    by_name = {entry["name"]: entry for entry in catalog}
    checked = []
    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get("tool"), str):
            raise _problem("The tool history contained a malformed result.")
        entry = by_name.get(record["tool"])
        if entry is None:
            raise _problem(f'The tool history named unknown tool "{record["tool"]}".')
        args = record.get("args")
        if not isinstance(args, dict) or not set(args).issubset(entry["param_names"]):
            raise _problem(f'The tool history for "{record["tool"]}" had malformed arguments.')
        if "error" not in record:
            raise _problem(f'The tool history for "{record["tool"]}" had no result status.')
        error = record.get("error")
        if error is None and set(args) != set(entry["param_names"]):
            raise _problem(f'The successful tool history for "{record["tool"]}" had incomplete arguments.')
        if error is not None and not isinstance(error, str):
            raise _problem(f'The tool history for "{record["tool"]}" had a malformed failure.')
        checked.append((entry, args, record.get("result"), error))
    return checked


def _decode_arguments(raw, entry):
    if isinstance(raw, str):
        def unique_pairs(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("duplicate argument")
                result[key] = value
            return result
        try:
            raw = json.loads(raw, object_pairs_hook=unique_pairs)
        except (ValueError, TypeError, RecursionError):
            raise _problem(f'The model gave malformed arguments for "{entry["name"]}".') from None
    if not isinstance(raw, dict) or set(raw) != set(entry["param_names"]):
        raise _problem(f'The model gave malformed arguments for "{entry["name"]}".')
    return raw


def _tool_reply(name, args, catalog, shape):
    if shape.get("max_tool_calls", 0) <= 0:
        raise EnglishError("The model tried to call a tool after using all allowed tool calls.",
                           stage="run", recoverable=True, problem="model budget", teach="model_budget")
    entry = next((item for item in catalog if item["wire_name"] == name), None)
    if entry is None:
        raise _problem(f'The model called unknown tool "{name}".')
    return {"tool_call": {"name": entry["name"], "args": _decode_arguments(args, entry)}}


def claude_tool_request(model, question, state, shape, complaint=None, max_tokens=16000):
    catalog = _tool_catalog(shape)
    messages = [{"role": "user", "content": _claude_user_content(question, state, shape, complaint)}]
    for index, (entry, args, result, error) in enumerate(_history_records(shape, catalog), 1):
        call_id = f"englishscript_call_{index}"
        messages.append({"role": "assistant", "content": [{
            "type": "tool_use", "id": call_id, "name": entry["wire_name"], "input": args,
        }]})
        output = {"result": result, "error": error}
        messages.append({"role": "user", "content": [{
            "type": "tool_result", "tool_use_id": call_id,
            "content": json.dumps(output, ensure_ascii=False), "is_error": error is not None,
        }]})
    body = {"model": model, "max_tokens": max_tokens, "messages": messages,
            "tools": [{"name": entry["wire_name"], "description": entry["name"],
                       "input_schema": entry["parameters"]} for entry in catalog]}
    if shape.get("max_tool_calls", 0) <= 0:
        body["tool_choice"] = {"type": "none"}
    else:
        body["tool_choice"] = {"type": "auto", "disable_parallel_tool_use": True}
    return body


def claude_tool_reply(response, shape):
    stop_reason = _field(response, "stop_reason")
    content = _field(response, "content", [])
    if not isinstance(content, (list, tuple)):
        raise _problem("Claude returned malformed content.")
    calls = [block for block in content if _field(block, "type") == "tool_use"]
    if len(calls) > 1:
        raise _problem("Claude returned more than one tool call; EnglishScript accepts one at a time.")
    if calls:
        if stop_reason not in (None, "tool_use"):
            raise _problem("Claude returned a tool call with an invalid stop reason.")
        call = calls[0]
        return _tool_reply(_field(call, "name"), _field(call, "input"), _tool_catalog(shape), shape)
    if stop_reason in ("refusal", "max_tokens"):
        return None
    texts = [_field(block, "text") for block in content if _field(block, "type") == "text"]
    if not all(isinstance(text, str) for text in texts):
        raise _problem("Claude returned malformed text.")
    return "\n".join(texts) if texts else None


def openai_tool_request(model, question, state, shape, complaint=None, max_output_tokens=None):
    catalog = _tool_catalog(shape, strict=True)
    input_items = [{"role": "user", "content": _openai_user_content(question, state, shape, complaint)}]
    for index, (entry, args, result, error) in enumerate(_history_records(shape, catalog), 1):
        call_id = f"englishscript_call_{index}"
        input_items.append({"type": "function_call", "call_id": call_id, "name": entry["wire_name"],
                            "arguments": json.dumps(args, ensure_ascii=False)})
        input_items.append({"type": "function_call_output", "call_id": call_id,
                            "output": json.dumps({"result": result, "error": error}, ensure_ascii=False)})
    body = {"model": model, "input": input_items, "instructions": "Use the listed tools only when needed. "
            "Return the final reply as text matching the requested EnglishScript type.", "store": False}
    body["tools"] = [{"type": "function", "name": entry["wire_name"],
                      "description": entry["name"], "parameters": entry["parameters"], "strict": True}
                     for entry in catalog]
    body["parallel_tool_calls"] = False
    if shape.get("max_tool_calls", 0) > 0:
        body["tool_choice"] = "auto"
    else:
        body["tool_choice"] = "none"
    if max_output_tokens is not None:
        body["max_output_tokens"] = max_output_tokens
    return body


def openai_tool_reply(response, shape):
    if _field(response, "status") not in (None, "completed"):
        return None
    output = _field(response, "output", [])
    if not isinstance(output, (list, tuple)):
        raise _problem("OpenAI returned malformed output.")
    calls = [item for item in output if _field(item, "type") == "function_call"]
    if len(calls) > 1:
        raise _problem("OpenAI returned more than one tool call; EnglishScript accepts one at a time.")
    if calls:
        call = calls[0]
        return _tool_reply(_field(call, "name"), _field(call, "arguments"), _tool_catalog(shape), shape)
    parts = [part for item in output if _field(item, "type") == "message"
             for part in (_field(item, "content", []) or [])]
    if any(_field(part, "type") == "refusal" for part in parts):
        return None
    texts = [_field(part, "text") for part in parts if _field(part, "type") == "output_text"]
    if not all(isinstance(text, str) for text in texts):
        raise _problem("OpenAI returned malformed text.")
    return "\n".join(texts) if texts else None
