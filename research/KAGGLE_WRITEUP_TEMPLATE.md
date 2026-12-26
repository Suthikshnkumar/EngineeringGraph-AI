# EngineeringGraph-AI: Constraint-First Reasoning for Physical Engineering

- Repo: <actual public repository URL>
- Commit SHA: <40-character SHA of final checked commit>
- Primary model_api: google-cloud/claude-opus-5-5 (proposed; confirm final declaration)
- Other models tested: <measured model IDs only>
- Dev score (29 tasks): <actual value> | $<actual mean>/task | <actual mean> min/task

## 1. Insights & Failures (25 pts)

- Motivation: published PLE results suggest incomplete hard-constraint satisfaction is a key bottleneck.
- <Observed baseline failure, specific task and evidence>
- <Measured effect of graph on score and failure pattern>
- <Measured effect of numerical checks/repair>
- <Measured effect of adaptive cost/turn budgeting>

### 1.1 Failure Breakdown

Figure 1: insert measured failure matrix from scripts/figures.py. Explain counts, definition, multiple-label policy, unknown labels, and examples.

### 1.2 Ablations

| Config | Dev (29) | Str (4) | Civ (9) | Elec (9) | Mech (7) | $/task |
|:-|:-:|:-:|:-:|:-:|:-:|:-:|
| Official baseline (run separately) | | | | | | |
| Internal baseline | | | | | | |
| + Evidence graph | | | | | | |
| + Numerical verification | | | | | | |
| **Submitted (full)** | | | | | | |

<Report one or two actual surprising/failed experiments; do not invent them.>

## 2. Architecture & Reasoning (25 pts)

Figure 2: insert research/figure2_architecture.png.

The prototype connects a sponsored model to an evaluator-only WebSocket tool bridge. Sourced variables and requirements form an engineering constraint graph. A restricted arithmetic evaluator recomputes dimensions and registered numerical constraints; unknown external checks remain unresolved. A feasible finite-candidate optimizer tests supplied choices without changing artifacts. Tool execution, bounded context, progressive artifact writing, deadline recovery and MCP access support long-horizon tasks. Specialized CAD/IFC or spreadsheet processing is delegated to available task tools.

<Walk through one actual development task with evidence, checks, artifacts, limitations and a licensed engineer's independently documented comparison.>

## 3. Cross-Model Generalizability (15 pts)

| model_api | Baseline | Yours | Delta | Tokens in/out/cached | $/task |
|:-|:-:|:-:|:-:|:-:|:-:|
| google-cloud/claude-opus-5-5 | | | | | |
| google-cloud/gemini-4-argon | | | | | |

<Compare paired tasks and identify model-independent benefits or regressions from actual data.>

## 4. Efficiency & Scaling (20 pts)

Figure 3: insert measured score-vs-cost plot. The prototype reserves time for finalization, limits model turns and retries, and uses explicit checkpoint state during context compaction. Native Claude requests use cache markers. <Report measured scaling trials and plateau, if observed; no inferred plateau without data.>

## 5. Reproducibility (15 pts)

- kit check: <actual result on SHA>
- kit artifacts: <actual result on SHA>
- Official dataset commit: <actual version>
- Artifacts: <manifest and run provenance>
- Judge/model configuration: <record non-secret details>

<Write up final limitations and conclusions. Stay under 2,000 words. Submit via Kaggle rather than leave a draft.>

Reference: Han et al. (2026), PLE: Physical-Engineering’s Last Exam, arXiv:2610.30537v2.
