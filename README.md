# EngineeringGraph-AI v1.0.0

**Constraint-first agent harness for Physical-Engineering’s Last Exam (PLE).**

This is an original Python prototype for the [Google PLE competition](https://www.kaggle.com/competitions/physical-engineerings-last-exam), targeting the public [protocol v1](https://github.com/google-research/ple/blob/main/docs/protocol.md). It is a GitHub-ready source repository, **not an evaluated Kaggle entry**. No dev-set scores, cost results, engineer comparisons, official artifacts, remote repository, or commit SHA are claimed.

Research motivation: Han et al., *PLE: Physical-Engineering’s Last Exam*, arXiv:2610.30537v2 (2026), describes the hard-gated objective used for most co-authored tasks, and reports that complete hard-constraint satisfaction is substantially harder than individual checks. We prioritize evidence-grounded feasibility before optimization. This implementation does not access the grader or reference deliverables.

![Architecture](research/figure2_architecture.png)

## 1. What is implemented

- **WebSocket protocol v1 server**: task, exec, read/write file, HTTP relay, usage, done, cancel.
- **Single sponsored model**: defaults to `google-cloud/claude-opus-5-5`; alternative `google-cloud/gemini-4-argon`. Uses only environment-injected endpoint/credentials. Native Claude Messages support uses prompt-cache marks; other models use OpenAI-compatible tool calling.
- **Evidence-linked engineering graph**: sourced scalar quantities, dependencies, constraint severity, dimension-aware arithmetic, and pass/fail/unknown status. Unrecognized units, missing evidence or external verification requirements remain unresolved.
- **Independent arithmetic checks and repair loop**: graph results inform subsequent LLM actions, with targeted external validation via sandbox scripts. The graph verifies only explicitly registered expressions, not full engineering codes.
- **Bounded candidate optimization**: enumerates up to 5,000 combinations of supplied discrete values; rejects candidates failing or lacking registered hard checks. No candidate is automatically applied to files.
- **Tools**: shell, numbered text reads, writes, image inspection, MCP discovery and calls, and basic artifact validation. CAD/BIM, spreadsheets, PDFs, numerical solvers and domain-specific code run through tools *available in the task environment*, not bundled specialized packages. A general LLM-driven parser/solver is not equivalent to a dedicated validated engineering library.
- **Deadline handling**: reserve time to complete artifacts, bound individual operations and retries, compact dialogue while preserving original task and in-memory checkpoint, stop on evaluator cancel.
- **Evaluation analysis**: a normalized CSV schema and figure generator for real measured dev data. The architecture figure is included; the two quantitative figures require actual runs and failure annotations.

The graph is intentionally conservative. It supports common SI and selected imperial units, simple arithmetic, and limited functions; use external tools for affine temperature conversions, complex geometry, general optimization, and code-specific procedures. The solver does not certify safety, replace a professional engineer, or guarantee completeness of extracted constraints. Never use this prototype as an authority for real-world engineering designs.

## 2. Quick local tests (no model credentials or Docker needed)

Run in Python 3.12:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m unittest discover -s tests -v
```

The tests cover numerical constraints, units, bounded optimization, model adapter requests using mocked HTTP, WebSocket smoke and cancel behavior, and MCP initialization/list/call. They do **not** establish official evaluator compatibility or benchmark performance.

## 3. Prepare your GitHub repository

On Windows, perform evaluation in **WSL2 Ubuntu** with Docker Desktop's WSL integration. Keep the entry in the Linux filesystem (e.g. `~/EngineeringGraph-AI`), not under `/mnt/c`.

Extract the ZIP. Open the `EngineeringGraph-AI` folder (the directory that contains `submission.yaml` and `serve.py`).

```bash
git init -b main
git config core.autocrlf input
git add -A
git commit -m "EngineeringGraph-AI v1.0 prototype"
```

If Git asks for identity, configure your own name/email. Create an empty repository named **EngineeringGraph-AI** at https://github.com/new (choose visibility permitted by the contest; no additional README or license). Replace YOUR_USERNAME below:

```bash
git remote add origin https://github.com/YOUR_USERNAME/EngineeringGraph-AI.git
git push -u origin main
git rev-parse HEAD
```

A source-only commit can be published now, but the competition submission needs a later commit containing the validated dev artifacts. Never commit credentials, task input corpora, hidden content or raw logs.

## 4. Official PLE evaluation

Source: [PLE repository](https://github.com/google-research/ple),
[official coding-agent guide](https://ple-bench.com/competition/agents),
[local evaluation instructions](https://github.com/google-research/ple/blob/main/eval/README.md).

Prerequisites: Docker running locally; uv; Harbor 0.20.0 with websockets; access to the official gated Hugging Face dev dataset; a Google Cloud project with authorized Vertex AI model access and billing. Model and grader calls may incur costs. Obtain access, confirm billing/quota, and start with a small trial. The full 29-task run is resource-intensive. Follow the kit's *current* instructions if they differ from this snapshot.

In a terminal, clone the official repository **beside** the separate entry:

```bash
cd ~
git clone https://github.com/google-research/ple.git
cd ~/ple
uv tool install harbor==0.20.0 --with websockets
export HF_TOKEN='<your Hugging Face read token>'
gcloud auth application-default login
export VERTEXAI_PROJECT='<your Google Cloud project ID>'
export MODEL_PROXY_KEY="$(openssl rand -hex 24)"
export MODEL_PROXY_URL=http://localhost:4000
kit/model_proxy/start.sh &
```

Do not paste secrets into files in the entry. Keep the proxy running and use the same shell/environment for evaluation. The kit's official docs explain model access, grader configuration and dataset authorization.

From the official repository directory:

```bash
# A quick schema/build/model/smoke/cancel check. Initial missing-artifact warning is expected.
uv run python -m kit check ~/EngineeringGraph-AI --cancel-test

# Small first run on a public development task (example ID from official docs).
uv run python eval/run.py ~/EngineeringGraph-AI --tasks engineers-estimate-check

# Once smoke and pilot work, run and grade all 29 development tasks.
uv run python eval/run.py ~/EngineeringGraph-AI

# Review generated files and export/results records; commit the real evaluator outputs.
git -C ~/EngineeringGraph-AI add -A
git -C ~/EngineeringGraph-AI commit -m "Official PLE development artifacts"
uv run python -m kit artifacts ~/EngineeringGraph-AI
uv run python -m kit check ~/EngineeringGraph-AI --cancel-test

git -C ~/EngineeringGraph-AI push
git -C ~/EngineeringGraph-AI rev-parse HEAD
```

The kit creates `artifacts/` itself. **Do not manually create, edit, or synthesize official artifacts or their manifest.** The final Git commit must contain the harness that actually produced them. If the harness/configuration changes, rerun all dev tasks. Verify the 29 tasks and the matching artifact manifest before using the SHA in Kaggle. The included helper `bash scripts/evaluate.sh ~/ple` is optional; use the individual commands if the initial check reports missing artifacts.

To inspect a run, use the official run's `results.json`, `export.json`, and verifier outputs documented in the PLE evaluation README. Do not make graders or their outputs available to the solver, even in dev mode. Grade and analyze separately.

## 5. Controlled ablations and cross-model comparison

Choose a model and variant **before** committing and evaluating. Example:
```bash
python scripts/configure.py --model claude-opus-5-5 --mode full
git add submission.yaml
git commit -m "Select Claude full harness"
```

Run all variants as independent revisions or separate repositories, preserving official run outputs outside the entry. Use the same 29 tasks, reasoning settings and scoring procedure. Suggested study:

| Mode | Functionality |
|---|---|
| baseline | generic task tools + common deadline and artifact safeguards |
| graph | baseline + evidence and dependency register |
| verify | graph + deterministic numerical graph checks |
| full | verify + candidate enumeration and periodic progress governor |

The local `baseline` is our own minimal ablation, **not** a measured official Claude Code/Pi/Antigravity baseline. For those comparisons, run the organizer's sample entry separately. Compare `full` with `baseline`, `graph`, and `verify` on the same model, then repeat on a second family. Use `--turns` and `--output-tokens` in the configuration script for budget scaling. The default has 200 turns and 16,000 max output tokens per model turn, with a 420-second final reserve (scaled down for short tasks). These are initial design decisions, not tuned optima.

## 6. Generate the mandatory research figures

The official evaluator produces results and logs; the required figure numbers follow the Kaggle template provided by the participant:

1. Failure matrix by discipline and type.
2. Architecture (already provided).
3. Development score versus inference cost.

Install plotting dependencies:
```bash
pip install -r requirements-research.txt
```

Copy `research/metrics_template.csv` to a private working CSV under `research/local/`. For **each actual configuration/model pair**, enter all 29 task rows using the official normalized score (0–1), measured model cost (USD, same pricing basis throughout), wall-clock minutes, input/output/cached tokens, task ID and discipline. If a task was unmeasured, do not fabricate a zero; rerun it or disclose that the configuration is incomplete. A measured score of zero is valid.

Review development trajectories and verifier outputs outside the solving agent. Set `failure_types` to semicolon-separated audited categories (multiple categories per task allowed): `drawing_misread;code_clause;unit_mismatch;hard_constraint;solver_nonconvergence;invalid_deliverable;early_stop;other`. Use `none` for no observed failure and `unknown` when you cannot establish the cause. Do not infer detailed failure causes merely from low scores. The script checks complete sets with exactly 4 structural, 9 civil, 9 electrical, and 7 mechanical tasks, plus matching IDs across configurations. This is a normalized manual export interface rather than a fragile parser assuming an unverified official JSON schema.

```bash
python scripts/figures.py --metrics research/local/metrics.csv \
  --failure-config full --failure-model google-cloud/claude-opus-5-5 \
  --out research/local/figures
```

The output includes the three PNGs and a summary CSV. Inspect labels and values before uploading figures to Kaggle. Quantitative charts are deliberately absent until real data are supplied.

## 7. Project description / submission

Use `research/KAGGLE_WRITEUP_TEMPLATE.md`. Record actual repo URL, final 40-character commit SHA, primary/other model_api declarations, dev score, cost/time, measured ablations, and the licensed-engineer comparison. Confirm both official checks pass for the exact commit. Submit the writeup through Kaggle; a draft is not judged.

## 8. Validation and limitations

See `VALIDATION.md`. The official starter repository wasn't available for a local checkout in the build environment; this prototype was implemented from the published protocol and configuration specification, not as a tested fork of an organizer starter. No live sponsored-model calls, Docker build, official kit check, artifacts validation, actual dev run or professional engineering evaluation has been performed. Verify with the official kit locally before claiming eligibility or performance.

References: [Han et al. (2026), arXiv:2610.30537](https://arxiv.org/abs/2610.30537); [Google PLE source and docs](https://github.com/google-research/ple).

License: Apache-2.0 (proposed for this original source; confirm that it is suitable before publishing).
