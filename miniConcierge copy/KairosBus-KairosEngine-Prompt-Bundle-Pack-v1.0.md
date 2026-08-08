% KairosBus & Kairos Engine: Full Architecture & Prompt Bundle Pack — v1.0

# Table of Contents

- Overview
- Architectural Intent
- End-to-End Component Architecture
- Kairos Prompt Bundle Canonical Model
- Prompt Embedding and Telemetry Fusion Formalism
- The miniSLM Reflex Prompt
- The miniConcierge Macro-Handoff Prompt
- Simulator Overview & Testing Formalism
- Theorems and Proofs
- Deployment and Release Checklist
- Appendix

## Overview

This document defines the complete architecture for prompt-bundle authoring, configuration, and execution within the **KairosBus** and **Kairos Engine**. It serves as the integration document tying together the 20ms real-time conversational physics loop (EDFT), the miniHDC hyperdimensional memory, the reflexive actuation of the miniSLM, and the deterministic macro-orchestration of miniConcierge.

## Architectural Intent

The Kairos Prompt Bundle architecture is intended to provide:

- Deterministic, latency-bounded ($<20$ms) prompt execution paths for conversational reflexes.
- A formalized method for embedding real-time physics telemetry (Strain $\epsilon$, Velocity $v(t)$, Kairos Potential $\kappa(t)$) directly into prompt bundles.
- Rigid zero-shot constraint prompts for the miniSLM, forbidding generative hallucination in favor of categorical classification (e.g., selecting a backchannel).
- A cryptographically sound prompt handoff mechanism for shifting from FLRT (Fluid Language Run Time) micro-orchestration to miniConcierge macro-orchestration.

## End-to-End Component Architecture

The Kairos execution architecture contains:

- `telemetry layer`: Ingests ASR partials and calculates $v(t)$ and $\sigma_{ij}$ via miniHDC.
- `physics evaluator`: Continuously evaluates $\kappa(t)$ against $K_{threshold}$ within the 20ms `SpinWait` loop.
- `reflex routing layer`: If $\kappa(t) > 0.95$, constructs the **Reflex Prompt** and invokes the miniSLM.
- `macro handoff layer`: If the miniSLM determines the user intent requires work, constructing the **Macro-Handoff Prompt** for miniConcierge.
- `evaluation layer`: Simulates high-friction dialogue traces to test prompt robustness under extreme latency constraints.

## Kairos Prompt Bundle Canonical Model

A Kairos prompt bundle is represented as:

$$
K_B = (id, P_{sys}, S_{HDC}, M, \Pi),
$$

where:

- $id$ is the stable bundle identifier (e.g., `bundle-kairos-reflex-v1.0`).
- $P_{sys}$ is the rigid system prompt defining the reflexive constraints.
- $S_{HDC}$ is the real-time context injection derived directly from the miniHDC hypervector $H(t)$.
- $M$ is telemetry metadata containing the current $\kappa(t)$ and $\sigma$ (Stress) values.
- $\Pi$ is the execution policy, strictly defining the timeout (e.g., `max_execution_time: 15ms`) and token limits (`max_tokens: 1`).

## Prompt Embedding and Telemetry Fusion Formalism

Unlike standard RAG, the Kairos Engine fuses physical telemetry directly into the prompt space. 

Let the core semantic vector of the conversation be $q_{sem}$ and the discourse state be $q_{disc}$. The prompt context vector $v_K$ passed to the SLM is a linear projection of the HDC state:

$$
v_K = W_{proj} \times H(t) + \lambda_{stress} \|\sigma\| 
$$

Where $W_{proj}$ is a learned projection matrix mapping the 10,000-dimensional bipolar vector into the SLM's continuous embedding space. This allows the prompt to implicitly convey urgency ($\|\sigma\|$) without relying on slow text generation.

## The miniSLM Reflex Prompt

When $\kappa(t)$ breaches the manifold, the KairosBus must execute a reflex. The miniSLM receives this highly constrained zero-shot prompt bundle.

**Bundle ID:** `kairos.reflex.v1.0.0`
**Execution Policy:** `timeout: 12ms`, `max_tokens: 1`, `temperature: 0.1`

### System Prompt Fragment ($P_{sys}$)
```text
You are the conversational reflex engine (miniSLM). You operate within a strict 20ms loop. 
Your goal is to dissipate conversational stress. You do NOT answer questions. You do NOT perform tasks.
You must output exactly ONE integer token corresponding to the most appropriate conversational action.

AVAILABLE ACTIONS:
0: SILENCE (Yield the floor, do nothing)
1: BACKCHANNEL_AGREE ("Mm-hmm", "Right", "Okay")
2: BACKCHANNEL_EMPATHY ("Oh wow", "I see", "That makes sense")
3: CLARIFY_NOUN ("Wait, which one?", "Who?")
4: CLARIFY_VERB ("Sorry, say that again?", "What did they do?")
5: MACRO_HANDOFF (User has issued a direct command requiring work. Handoff to Concierge.)

DECISION RULES:
- If User Velocity is HIGH and Stress is LOW: Output 0.
- If User Velocity drops to ZERO and Stress is HIGH: Output 3 or 4.
- If User gives a command (e.g., "Write this down"): Output 5.
```

### Context Injection Fragment ($S_{HDC}$)
```json
{
  "telemetry": {
    "kappa": 0.96,
    "velocity_bits_per_tick": 4,
    "stress_tensor_norm": 0.88,
    "current_discourse_state": "USER_PAUSED_MID_THOUGHT"
  },
  "semantic_buffer_last_5_words": "I need you to generate"
}
```

## The miniConcierge Macro-Handoff Prompt

If the miniSLM selects Action `5: MACRO_HANDOFF`, the KairosBus suspends the 20ms loop and triggers the heavy-duty macro-orchestrator.

**Bundle ID:** `kairos.macro.handoff.v2.35`
**Execution Policy:** `timeout: 30000ms`, `max_tokens: 4096`, `temperature: 0.4`

### System Prompt Fragment ($P_{sys}$)
```text
You are the miniConcierge Macro-Orchestrator. The real-time FLRT engine has yielded control to you because the user issued a direct command.

Your job is to:
1. Parse the semantic buffer to identify the core task.
2. Formulate a TimeScope to lock the temporal anchor of this task.
3. Execute the requested capabilities (e.g., Web Scrape, API Call).
4. Generate the final Evidence Bundle.

You must reply strictly using the TimeScope JSON Schema.
```

### Context Injection Fragment ($S_{HDC}$)
```json
{
  "anchor_now_utc": "2026-06-09T15:00:00Z",
  "capabilities_allowed": ["WebScrape", "DocumentGeneration"],
  "semantic_buffer": "I need you to generate the real estate contract for the property we just discussed and save it."
}
```

## Simulator Overview & Testing Formalism

The Kairos Prompt Bundle Simulator does not evaluate "accuracy" in the traditional sense; it evaluates **Stress Dissipation**.

The simulator feeds a stream of simulated 20ms ASR partials into the KairosBus.
1. It injects a high-friction conversational trace (e.g., rapid turn-taking interruptions).
2. It tracks the rising Stress Tensor ($\sigma$).
3. It measures the wall-clock latency of the `miniSLM` response using the Reflex Prompt.
4. It computes the $\Delta \sigma$ (Change in Stress) after the reflex audio is played.

If a prompt revision causes the `miniSLM` execution to exceed 15ms (violating the 20ms budget), the build instantly fails the CI pipeline.

## Theorems and Proofs

### Theorem 1.1 (Prompt Evaluation Latency Bound)
For any prompt length $|P_{sys}| < L_{max}$, if the model weights are $W4A8$ quantized and executed via `NPUAcceleratedAdapter`, the Time-To-First-Token ($TTFT$) is strictly bounded:

$$
TTFT \le \frac{|P_{sys}|}{B_{memory}} + C_{overhead} < 12ms
$$

Where $B_{memory}$ is the unified memory bandwidth of the NPU, and $C_{overhead}$ is the ONNX context switching time. Because $|P_{sys}|$ is fixed at compilation time, the 20ms cap is mathematically guaranteed for the Reflex Prompt.

## Deployment and Release Checklist

- [ ] Validate Reflex Prompt JSON syntax and Token Limits.
- [ ] Run the 100,000-tick high-friction trace simulator.
- [ ] Verify 99.9th percentile TTFT remains $< 15$ms.
- [ ] Hash the prompt bundle and sign with the Release Key.
- [ ] Promote to `miniConcierge.Core` artifact registry.

## Appendix

Suggested artifact files:

- `kairos_reflex_prompt.json`
- `macro_handoff_schema.json`
- `latency_simulator_report.md`
