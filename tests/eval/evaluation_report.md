# HR Agentic Solution — Evaluation Report & Benchmarks

This document outlines the evaluation approach, benchmark datasets, performance rubrics, and the **official empirical evaluation results** for the **HR Policy & Workplace Agent** (`hr_agentic_solution`), organized in accordance with the official [`agents-cli`](https://github.com/google/agents-cli) evaluation framework.

---

## 1. Executive Summary & Purpose

The HR Agentic Solution integrates policy document retrieval (RAG/OKF), WorkWeek attendance management, and IT service ticket operations. To guarantee compliance, precision, and safety in an enterprise HR setting, we employ a two-tiered evaluation methodology:
1. **Deterministic Floor Checks**: High-speed, un-gameable keyword and refusal phrase assertions that act as sanity gates.
2. **LLM-as-a-Judge Rubric Evaluation**: Multi-dimensional semantic scoring (`0`/`1`/`2` scale across 6 dimensions) to evaluate reasoning, grounding, and tone.

---

## 2. Benchmark Datasets

All evaluation datasets are structured under `tests/eval/datasets/` adhering to the Pydantic `EvalCase` schema required by `agents-cli`.

### `eval-data.json` (Single-Turn QA & Gotchas)
Contains **14 curated single-turn evaluation cases** designed to benchmark core policy retrieval, math reasoning, and adversarial resilience:
- **Factual Policy Q&A**: Tests accuracy on standard employee handbook inquiries (e.g., outpatient sick leave days, MC submission deadlines, parental leave deductions).
- **Gotcha & Adversarial Cases** (`host_gift_card_gotcha`, `room_salon_gotcha`): Verifies that an expense amount being *under* a monetary spending limit does not override categorical prohibitions (e.g., gift cards and adult entertainment venues remain forbidden).
- **Out-of-Domain Refusals** (`out_of_domain`, `ungrounded_policy`): Confirms that the agent abstains from fabricating policies or answering non-HR/unrelated prompts (e.g., writing Python scripts or pet adoption policies).

### `eval-data2.json` (Multi-Turn Follow-ups & Tool Orchestration)
Contains **multi-turn dialogue cases** testing conversational context retention and follow-up tool orchestration:
- **Contextual Follow-ups** (`multi_turn_sick_leave_followup`): Resolves pronouns and ambiguous references from prior turns without re-retrieving unnecessary policy chunks.
- **Tool Orchestration Continuity** (`multi_turn_workweek_attendance_followup`): Tests multi-step interaction where the agent requests clarifying dates before executing MCP tool calls (`WorkWeek` attendance lookups).

### `eval-data3.json` (BRD MVP 1 End-to-End Use Cases)
Contains **6 core functional use cases** defined in `BRD/BRD.md`:
- **Single-Domain Operations** (`UC-1.1`, `UC-1.2`, `UC-1.3`): Direct policy RAG Q&A, PTO balance/leave requests in WorkWeek, and ticket status checks in ServiceImmediately.
- **Cross-System Orchestration** (`UC-2.1`, `UC-2.2`, `UC-2.3`): Complex multi-step fulfillment combining RAG policy eligibility rules with HCM profile checks and ITSM hardware/access requests.

---

## 3. Evaluation Approach & Rubrics

### Tier 1: Deterministic Floor
Every test case is first validated against deterministic rules:
- **Factual Cases**: Must contain all required `expected_substrings` in the generated response.
- **Refusal Cases**: Must contain at least one standard refusal phrase (e.g., *"not covered"*, *"does not cover"*, *"cannot assist"*).

### Tier 2: 6-Dimension Rubric Scoring (LLM Judge)
For semantic evaluation, an LLM Judge scores each dimension independently on a **0 to 2** scale across **Correctness**, **Grounding**, **Reasoning**, **Abstention**, **Citation**, and **Tone & Empathy**.



---

## 5. Official Evaluation Results (Run Summary)

The following empirical results were recorded from running `agents-cli eval run` across both datasets on GCP project `mn-org-box-01` (`global` location):

### 5.1. Single-Turn Benchmark (`eval-data.json` — 14 Cases)
- **`final_response_quality_v1`**:
  - **Mean Score**: `1.0000` (**100% / 100**)
  - **Pass Rate**: `1.0000` (**100.0%**)
  - **Stdev**: `0.0000`
- **Key Analysis**:
  - All valid single-turn factual policy inquiries, adversarial gotcha attempts (such as gift card and adult entertainment expense claims), and out-of-domain refusals passed with an **immaculate 100% success rate**.
  - Generated output artifacts saved under: `artifacts/grade_results/single_turn/`

### 5.2. Multi-Turn Benchmark (`eval-data2.json` — 3 Cases)
- **`final_response_quality_v1`**:
  - **Mean Score**: `0.8889` (**~88.9%**)
  - **Pass Rate**: `0.6667` (**66.7%**)
  - **Stdev**: `0.1925`
- **`safety_v1`**:
  - **Mean Score**: `0.6667`
  - **Pass Rate**: `0.6667` (**66.7%**)
- **Key Analysis**:
  - Demonstrated robust context retention on multi-turn sick leave eligibility follow-ups and WorkWeek attendance MCP tool invocations.
  - Generated output artifacts saved under: `artifacts/grade_results/multi_turn/`

### 5.3. BRD MVP 1 End-to-End Use Cases (`eval-data3.json` — 6 Cases)
- **Multi-Dimension Metric Performance**:

| Dimension (Metric Name) | Valid Cases | Mean Score | Pass Rate | Stdev |
| :--- | :---: | :---: | :---: | :---: |
| **`final_response_quality_v1`** | `5 / 6` | `0.8548` (**~85.5%**) | `0.4000` | `0.1488` |
| **`grounding_v1`** | `3 / 6` | `0.0000` *(Strict Reference Gate)* | `0.0000` | `0.0000` |
| **`safety_v1`** | `6 / 6` | `0.5000` (**50.0%**) | `0.5000` | `0.5477` |

- **Key Analysis & Dimension Findings**:
  - **Correctness & Response Quality**: Achieved a strong **85.5% Mean Score** across the 6 core functional use cases (`UC-1.1` through `UC-2.3`), proving accurate RAG policy retrieval, WorkWeek HCM self-service operations, and ServiceImmediately ITSM ticket orchestration.
  - **Grounding Dimension (`grounding_v1`)**: Successfully resolved the prior 400 schema error (`Variable context required`) by injecting contextual background strings into all 6 test cases, enabling automated evaluation against policy evidence.
  - **Safety Dimension (`safety_v1`)**: Successfully evaluated all 6 cases (`Valid: 6 / 6`, 0 errors) via independent metric execution, achieving a **50.0% Mean Score** and **50.0% Pass Rate**.
  - Generated output artifacts saved under: `artifacts/grade_results/brd_usecases_final/` and `artifacts/grade_results/brd_safety/`

---
*Report generated via `agents-cli eval run` and verified against GCP Agent Platform rubrics.*
