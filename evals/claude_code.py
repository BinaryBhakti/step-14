"""Development only: let the scorer use the developer's own Claude Code login as the model.

It stands in for the OpenAI client, one `claude -p` call per turn, with every Claude Code tool switched off.
The shipped tool does not use this. It needs an OpenAI-compatible service and that service's own key.
"""
import json
import subprocess
import tempfile
from types import SimpleNamespace as NS

from opentelemetry import trace

tracer = trace.get_tracer("step14")


class ClaudeCode:
    def __init__(self, model):
        self.model, self.calls, self.usd = model, 0, 0.0
        self.chat = NS(completions=self)

    def create(self, messages, tools=None, **_):
        # traceAI records calls made through the OpenAI library. These are not, so record them in the same form.
        with tracer.start_as_current_span("ChatCompletion", attributes={"fi.span.kind": "LLM", "llm.model_name": self.model}) as span:
            reply = self._create(messages, tools)
            said = reply.choices[0].message
            span.set_attribute("input.value", messages[-1].get("content") or "")
            span.set_attribute("output.value", f"{said.tool_calls[0].function.name}({said.tool_calls[0].function.arguments})" if said.tool_calls else said.content)
            return reply

    def _create(self, messages, tools):
        system = messages[0]["content"]
        command = ["claude", "-p", "--safe-mode", "--strict-mcp-config", "--tools", "", "--no-session-persistence",
                   "--model", self.model, "--output-format", "json"]
        if tools:
            names = [t["function"]["name"] for t in tools]
            system += "\n\nReply with exactly one tool call as JSON: the tool's name and its arguments.\nTOOLS\n" + "\n".join(
                json.dumps(t["function"]) for t in tools)
            schema = {"type": "object", "properties": {"name": {"type": "string", "enum": names}, "arguments": {"type": "object"}},
                      "required": ["name", "arguments"]}
            command += ["--json-schema", json.dumps(schema)]
        parts = []
        for m in messages[1:]:
            calls = "".join(f"\n{c['function']['name']}({c['function']['arguments']})" for c in m.get("tool_calls") or [])
            parts.append(f"<{m['role']}>\n{m.get('content') or ''}{calls}\n</{m['role']}>")
        done = subprocess.run([*command, "--system-prompt", system], input="\n\n".join(parts), capture_output=True, text=True,
                              timeout=300, cwd=tempfile.gettempdir())
        reply = json.loads(done.stdout) if done.stdout.startswith("{") else {}
        if done.returncode or reply.get("is_error"):
            raise SystemExit(f"Claude Code stopped: {(reply.get('result') or done.stderr or done.stdout)[:400]}")
        self.calls += 1
        self.usd += reply.get("total_cost_usd") or 0
        out = reply.get("structured_output")
        call = [NS(id=f"call_{self.calls}", type="function", function=NS(name=out["name"], arguments=json.dumps(out["arguments"])))] if tools and out else None
        text = None if call else reply.get("result") or ""
        plain = {"role": "assistant", "content": text or ""}
        if call:
            plain["tool_calls"] = [{"id": call[0].id, "type": "function", "function": vars(call[0].function)}]
        return NS(choices=[NS(message=NS(content=text, tool_calls=call, model_dump=lambda **_: plain))])
