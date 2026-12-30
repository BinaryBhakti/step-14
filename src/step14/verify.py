"""The proof check. A diagnosis stands only if its quote is really in the step it names."""
from .checks import content, final_step, is_error, recovered


def squash(text):
    return " ".join(str(text).split())


def check_proof(run, step_number, quote):
    """Return None if the proof holds, otherwise the reason it does not."""
    step = next((s for s in run["steps"] if s["step"] == step_number), None)
    if step is None:
        return f"There is no step {step_number}. Use a step number from the outline."
    if len(squash(quote)) < 4:
        return "The quote is empty or too short. Copy a short exact piece of text from the step."
    if squash(quote) not in squash(content(step)):
        elsewhere = [s["step"] for s in run["steps"] if squash(quote) in squash(content(s))]
        hint = f"It is in step {elsewhere[0]}." if elsewhere else "Read the step again and copy the text exactly."
        return f"That quote is not in step {step_number}. {hint}"
    if is_error(step) and recovered(run, step) and step is not final_step(run):
        return f"Step {step_number} failed, but the run dealt with it later. Look for a problem that was never fixed."
    return None
