# Architecture Freeze

This is the single source of truth for the miniConcierge MVP architecture.

## Must Have Components
- **Chat UI**: The investor-facing surface for interacting with the system.
- **Intent Compiler**: Parses user input into actionable intents.
- **PlannerAgent**: Generates a DAG of execution steps based on the intent.
- **ExecutorAgent**: Executes individual steps in the DAG, utilizing the Tool Sandbox.
- **VerifierAgent**: Verifies the results of the execution against the original intent.
- **DAG Viewer**: Visualizes the execution graph (more valuable than 5 new features).
- **Memory Explorer**: Interface for exploring the agent's contextual memory.
- **Tool Sandbox**: Secure environment for executing tools (hardcoded tools acceptable for MVP).
- **Observability**: Tracing for every execution (Intent, Plan, Agent, Tool, Memory) using OpenTelemetry, Serilog, Prometheus, and Grafana.

## Data Flow
1. User provides input via Chat UI.
2. Intent Compiler extracts intent.
3. PlannerAgent generates execution DAG.
4. ExecutorAgent runs tasks in the Tool Sandbox.
5. VerifierAgent validates the outcome.
6. Execution results and memory are exposed via the Dashboard and DAG Viewer.
