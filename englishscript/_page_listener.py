"""Who answers a page's questions: recorded answers inside the page, or a server that holds the keys."""

import json

from .models import Listeners, connect, problem

HEADERS = {"Content-Type": "application/json"}


async def _post(url, payload):
    from pyodide.http import pyfetch
    return await (await pyfetch(url, method="POST", headers=HEADERS, body=json.dumps(payload))).json()


def ask_server(url, post=_post):
    """Listeners that pass each question to the server at this address and wait for its answer."""
    async def sent(payload):
        try:
            reply = await post(url, payload)
        except Exception as error:  # noqa: BLE001 - whatever went wrong, nobody answered
            raise problem(f"The server that answers questions could not be reached: {error}.") from None
        if not isinstance(reply, dict) or "answer" not in reply:
            said = reply.get("error") if isinstance(reply, dict) else None
            raise problem(str(said or "The server that answers questions gave no answer."))
        return reply["answer"]

    def model(question, state, shape, complaint):
        return sent({"mode": "ask", "question": question, "state": _plain(state), "shape": shape,
                     "complaint": complaint})

    def judge(question, state, choices, meanings):
        return sent({"mode": "judge", "requests": [{"question": question, "state": _plain(state), "choices": choices,
                                                    "meanings": meanings, "scale": False}], "single": True})

    def judges(requests):
        return sent({"mode": "judge", "requests": [dict(request, state=_plain(request["state"]))
                                                   for request in requests]})

    return Listeners(model, judge, judges)


def _plain(state):
    if state is not None and not isinstance(state, str):
        raise problem("A page can only ask its server about text.")
    return state


def answer_question(listeners, payload):
    """The reply to one question that a page sent. The answer is a value that JSON can hold."""
    if payload["mode"] == "ask":
        if listeners[0] is None:
            raise problem("No model that writes is listening.")
        return listeners[0](payload["question"], payload["state"], payload["shape"], payload["complaint"])
    if listeners.judges is None:
        raise problem("No judge is listening.")
    answers = listeners.judges(payload["requests"])
    return answers[0] if payload.get("single") else list(answers)


def page_listeners(answers, ai_proxy):
    """The listeners of a packed page: `answers` is the path of its recorded answers."""
    if ai_proxy:
        return ask_server(ai_proxy)
    return connect("replay:" + answers) if answers else Listeners(None, None)
