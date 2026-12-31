# Step 14

Your AI agent did 20 steps and got it wrong. **Step 14 finds the step that broke the run, shows the proof, and suggests the first fix.** If it cannot prove anything, it says "not sure".

Built for [Future AGI Hacks](https://spaces.geekroom.co.in/hackathons/future-agi-hacks).
Track: Best use of TrajectDB. Problem statement: Engineering at enterprise scale.

![Step 14 names the step that broke a run, quotes the proof and shows how it was found](docs/page.png)

**[Watch the two-minute demo](https://github.com/BinaryBhakti/step-14/releases/download/v1.0/step-14-demo.mp4)**

## The problem

A failed agent often still ends with "Done". To find what went wrong, someone reads the whole log, step by step. Researchers describe the same problem:

- The Who&When paper calls finding the agent and step responsible for a failure "underexplored and labor-intensive". The best method it tested found the exact step 14.2% of the time ([paper](https://arxiv.org/abs/2505.00212)).
- The TRAIL paper says today's methods rely on people reading long traces, which does not scale ([paper](https://arxiv.org/abs/2505.08638)).
- The AgentRx paper built an automatic tool for the same job, to reduce its human cost ([paper](https://arxiv.org/abs/2602.02475)).

Step 14 is for developers who run agents in numbers: give it a folder of runs, and read only the steps that matter.

## Run it

You need [uv](https://docs.astral.sh/uv/) and TrajectDB.

```bash
brew install uv future-agi/tap/trajectdb
git clone https://github.com/BinaryBhakti/step-14 && cd step-14
uv sync

uv run step14 diagnose samples --no-model   # rule checks, no AI model or key needed
uv run step14 serve --no-model              # the web page, at http://127.0.0.1:8014
```

Step 14 starts its own local TrajectDB on port 14318. Tested on a Mac; it has not been tried on Linux or Windows.

Rule checks cannot see reasoning mistakes, so they pass two of the 12 samples that did fail. The AI investigator catches both.

**With Docker instead of Homebrew**, start TrajectDB yourself and tell Step 14 where it is:

```bash
docker run -d --rm --name trajectdb -p 127.0.0.1:4318:4318 ghcr.io/future-agi/trajectdb:v1.12.0 \
  serve --data /data --bind 0.0.0.0:4318 --allow-insecure-bind
export TRAJECTDB_URL=http://127.0.0.1:4318
```

This keeps data only until the container stops. Tested with TrajectDB 1.12.0 (Docker) and 1.13.2 (Homebrew).

**With the AI investigator**, use any OpenAI-compatible service:

```bash
cp .env.example .env    # then fill in the model settings
uv run --env-file .env step14 diagnose path/to/runs
```

Or use a free local model (about 5 GB to download; needs around 8 GB of free memory and is slow):

```bash
ollama pull qwen3:8b && ollama create step14-qwen3 -f Modelfile
uv run step14 diagnose samples
```

## Give it your runs

`step14 diagnose` takes a JSON or JSONL file, or a folder of them, and writes `results/diagnosis.json`. It reads OpenTelemetry traces (including traceAI's), TrajectDB spans, Omega trajectories, simple step lists, and chat histories in the OpenAI, Anthropic and LangChain styles. In a folder, files that are not agent runs are skipped with a message. The smallest useful run:

```json
{"id": "run-1", "goal": "Email Bo", "steps": [
  {"kind": "tool", "name": "send_email", "args": {"to": "bo"}, "error": "timeout"},
  {"kind": "assistant", "text": "I emailed Bo."}]}
```

If you already know every run failed, add `--assume-failed`.

## How it works

1. **Load.** Runs go into TrajectDB. Every later stage reads them from there.
2. **Check.** SQL and trajectory queries find errors, empty results and repeated calls. Rules then drop the ones the run recovered from, and look for invented IDs, broken limits, skipped checks and claims with no action behind them.
3. **Investigate.** If the rules find no solid proof, an AI agent takes over. It reads a run whole when it fits. A longer one it first reads section by section, then goes back to the steps that matter. Its tools are read-only: read steps, search, and compare with a similar run (`DIFF TRAJECTORIES`). The page lists what it did.
4. **Verify.** Plain code checks that the agent's quote really is in the step it blames.
5. **Learn.** You approve or reject each diagnosis. Only approved ones are used as lessons later.

## How it avoids hallucinating

The AI model never has the last word. It must quote the step it blames, and code checks that the quote is there, character for character apart from spacing. A wrong quote is sent back with the reason. After three rejected answers the verdict becomes "not sure" and no step is blamed. An error that the run later recovered from is also rejected as a cause. The recorded run is treated as evidence, so instructions written inside it are not followed.

## Results

The final test, run once on 31 December 2026, on runs Step 14 had never been tried on. The tool was not changed afterwards. The model was Claude Haiku 5.5.

**Real failures.** 92 failed runs from [Who&When](https://github.com/mingyin1/Agents_Failure_Attribution), where people marked the step at fault:

| | Exact step found |
|---|---|
| Blame the first error | 0 of 92 |
| Always blame step 1 | 22 of 92 (24%) |
| **Step 14 with AI** | **36 of 92 (39%)** |

**Long runs are unsolved.** It found the step in 33 of 70 runs with up to 10 steps, 3 of 5 with 11 to 24 steps, and none of the 17 with 25 or more. On the practice runs that last group was 3 of 21.

Every run in this set failed, and the scorer tells Step 14 so, so this says nothing about false alarms.

**Planted faults.** 60 runs with one planted fault and 30 healthy ones:

| | Failures caught | Exact step found | False alarms |
|---|---|---|---|
| Blame the first error | 6 of 60 | 6 of 60 | 4 of 30 |
| Step 14, rules only | 43 of 60 | 43 of 60 | 0 of 30 |
| **Step 14 with AI** | **60 of 60** | **52 of 60** | **0 of 30** |

**Read the second table with care.** We made these runs, so it flatters the tool. The final test used different jobs, tools and wording from the practice runs.

On the practice runs used to build it, the same version found 35 of 92 real failures, and 57 of 60 planted ones with 0 false alarms. An early version raised 6 false alarms. We fixed that by telling the investigator that an optional check is not a failure, and by adding delivery details that our healthy refund runs lacked.

Agent Learning Kit confirmed that all 169 quotes given as proof in the final test really are in the steps they name.

```bash
uv run python evals/make_runs.py && uv run python evals/fetch_who_and_when.py
uv run python evals/score.py planted practice
uv run python evals/future_agi.py planted practice rules
```

Add `--model` to use your configured AI service. We scored with `--claude-code haiku`, which uses the developer's own Claude Code login. That option is for development only; the tool itself never uses it.

## How Future AGI is used

- **TrajectDB** stores the runs, finds suspects, searches, compares runs and keeps approved lessons.
- **traceAI** traces the investigator's own model calls, to the Future AGI dashboard if keys are set, otherwise to the local TrajectDB.
- **Agent Learning Kit** checks two things on saved results: the step is right, and every quote is real.

**One thing they helped fix:** following the investigator's calls on an outage run showed it blaming the right step and being refused three times. Our own check read "a 25% error rate" in the final message as the agent admitting failure. Fixing it raised the practice score from 54 to 57 of 60.

Here is one full investigation and the Agent Learning Kit scores, both recorded locally ([page](docs/trace-and-evals.html), [raw trace](docs/trace.json)):

![The trace of one investigation, call by call, and the Agent Learning Kit scores](docs/trace-and-evals.png)

## Limits

- It is weak on long runs whose mistakes leave no error. In the final test it found the exact step in none of the 17 real failures with 25 or more steps. It tends to blame the late step where the agent guessed, while people blamed the early step that missed the information.
- It names one step, the earliest one it can prove. Runs with several unrelated faults show only the first.
- The rules understand English tool names and messages. When a name is unfamiliar they raise a lead for the AI investigator, not an accusation, so `--no-model` finds less on such runs. With every tool renamed and every ID changed, Step 14 with AI found the exact step in 47 of the 60 planted faults, with 0 false alarms on 30 healthy runs.
- The page has no login and listens only on your own computer.
- With a cloud model, the text of your runs is sent to that provider.

## Fair play

In the demo video, every screen is a real recording with the waits cut out. The voice is computer-made (Kokoro, open source). The real failure it shows is a practice run, picked because Step 14 gets it right every time; the Results section shows how often it does not.

All code here was written for this hackathon from 30 December 2026. Nothing was built before 15 December. It was built with Claude Code, an AI coding assistant. Sample and planted runs are synthetic and all names in them are invented. Who&When is downloaded by a script, not included; its repository is MIT-licensed. Its correct answers are removed before Step 14 sees the runs.
