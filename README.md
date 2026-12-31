# Step 14

Your AI agent did 20 steps and got it wrong. **Step 14 finds the step that broke the run, shows the proof, and suggests the first fix.** If it cannot prove anything, it says "not sure".

Built for [Future AGI Hacks](https://spaces.geekroom.co.in/hackathons/future-agi-hacks).
Track: Best use of TrajectDB. Problem statement: Engineering at enterprise scale.

> **Work in progress.** Results below are on practice runs. The locked runs are scored once, before submission.

## Run it

You need [uv](https://docs.astral.sh/uv/) and TrajectDB.

```bash
brew install uv future-agi/tap/trajectdb
git clone https://github.com/BinaryBhakti/step-14 && cd step-14
uv sync

uv run step14 diagnose samples --no-model   # rule checks, no AI model or key needed
uv run step14 serve --no-model              # the web page, at http://127.0.0.1:8014
```

Step 14 starts its own local TrajectDB on port 14318. To use one you already run, set `TRAJECTDB_URL`.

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
3. **Investigate.** If the rules find no solid proof, an AI agent reads the run with read-only tools: read steps, search, and compare with a similar run that worked (`DIFF TRAJECTORIES`).
4. **Verify.** Plain code checks that the agent's quote really is in the step it blames.
5. **Learn.** You approve or reject each diagnosis. Only approved ones are used as lessons later.

## How it avoids hallucinating

The AI model never has the last word. It must quote the step it blames, and code checks that the quote is there, character for character apart from spacing. A wrong quote is sent back with the reason. After three rejected answers the verdict becomes "not sure" and no step is blamed. An error that the run later recovered from is also rejected as a cause. The recorded run is treated as evidence, so instructions written inside it are not followed.

## Results

All on practice runs, 31 December 2026. The model was Claude Haiku 5.5.

**Real failures.** 92 failed runs from [Who&When](https://github.com/mingyin1/Agents_Failure_Attribution), where people marked the step at fault:

| | Exact step found |
|---|---|
| Blame the first error | 0 of 92 |
| Always blame step 1 | 13 of 92 |
| Step 14 with AI | 37 of 92 (40%) |

It does better on short runs (28 of 59) than on long ones (9 of 33). Every run in this set failed, so it says nothing about false alarms. The scorer tells Step 14 that the runs failed.

**Planted faults.** 60 runs with one planted fault and 30 healthy ones:

| | Exact step found | False alarms |
|---|---|---|
| Blame the first error | 6 of 60 | 2 of 30 |
| Step 14, rules only | 57 of 60 | 0 of 30 |
| Step 14 with AI | 57 of 60 | 0 of 30 |

The AI score moves a little between tries. An earlier try of a slightly older version found 59.

**Read the second table with care.** We made these runs and the rules, so it flatters the tool. An early version raised 6 false alarms. We fixed that by telling the investigator that an optional check is not a failure, and by adding delivery details that our healthy refund runs lacked.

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

## Limits

- It is weak on long runs whose mistakes leave no error. On the 21 practice runs with 25 or more steps, it found the exact step in 3. It tends to blame the late step where the agent guessed, while people blamed the early step that missed the information.
- It names one step, the earliest one it can prove. Runs with several unrelated faults show only the first.
- The rules understand English tool names and messages. When a name is unfamiliar they raise a lead for the AI investigator, not an accusation, so `--no-model` finds less on such runs. With every tool renamed and every ID changed, Step 14 with AI found the exact step in 47 of the 60 planted faults, with 0 false alarms on 30 healthy runs.
- The page has no login and listens only on your own computer.
- With a cloud model, the text of your runs is sent to that provider.

## Fair play

All code here was written for this hackathon from 30 December 2026. Nothing was built before 15 December. It was built with Claude Code, an AI coding assistant. Sample and planted runs are synthetic and all names in them are invented. Who&When is downloaded by a script, not included; its repository is MIT-licensed. Its correct answers are removed before Step 14 sees the runs.
