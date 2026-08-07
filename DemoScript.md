# MVP Demo Script

**Objective:** Someone unfamiliar with the system must understand the flow in under 5 minutes.

## The Scenario
**User Story:** "Find top AI orchestration frameworks."

## The Flow
1. **Chat UI:** User enters the prompt.
2. **Intent:** The Intent Compiler processes the request and maps the core objective.
3. **DAG Generation:** The PlannerAgent visualizes the proposed execution plan in the DAG Viewer.
4. **Execution:** The ExecutorAgent traverses the pipeline. Traces are shown via Observability tools.
5. **Verification:** The VerifierAgent confirms the results and updates memory.
6. **Result Presentation:** The system outputs the final response in the Chat UI.
