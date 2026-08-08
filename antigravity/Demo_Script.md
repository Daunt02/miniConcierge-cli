# MiniConcierge Demo v0 Script

1. Open your terminal. Clone the repository and navigate into the project:
   `git clone https://github.com/example/miniConcierge-Demo-v0.git && cd miniConcierge-Demo-v0`
2. Start the isolated environment:
   `docker compose up --build -d`
   *Wait 30 seconds for health checks to pass.*
3. Open your browser and navigate to `http://localhost:8080`.
4. Log in using the default admin JWT provided in the `README.md`.
5. Navigate to `Chat.vue` and run the following scenarios:
   - **Scenario 1:** "Schedule a meeting with John for tomorrow at 3 PM and save it to my session."
   - **Scenario 2:** "Find my meeting with John and query the weather for that time."
   - **Scenario 3:** "Summarize the persistent memory file for project Alpha."
6. Open Grafana at `http://localhost:3001` (provided via local telemetry sidecar) to view the deterministic DAG trace of the workflows.
