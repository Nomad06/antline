"""The wizard's routes: the step state, one step as a job, a skip, and the
doctor report the last screen shows."""
from .. import doctor
from ..studio import wizard
from .jobs import JOBS


def _run(params, body, query):
    step, body = params["step"], body or {}
    wizard.check_step(step)
    answers, routing_hash = wizard.check_answers(body.get("answers", {})), body.get("hash")
    wizard.check_routing_hash(answers, routing_hash)
    return {"job": JOBS.start("setup", lambda emit: wizard.run_step(step, answers, emit,
                                                                    routing_hash))}


def register(router):
    router.add("GET", "/api/setup", lambda params, body, query: wizard.state())
    router.add("POST", "/api/setup/<step>", _run)
    router.add("POST", "/api/setup/<step>/skip",
               lambda params, body, query: wizard.skip_step(params["step"]))
    router.add("GET", "/api/doctor", lambda params, body, query: doctor.report())
