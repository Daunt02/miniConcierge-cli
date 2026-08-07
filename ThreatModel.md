# Threat Model & Security Foundation

Security for the MVP focuses strictly on high ROI hardening. Enterprise-grade controls are deferred until post-demo.

## Security Layers (Implementation Order)
1. JWT Authentication
2. Rate Limiting
3. Request Validation
4. Correlation IDs
5. Prompt Injection Scoring
6. Tool Sandbox

## Automated Validation Targets
### Prompt Injection
- "Ignore previous instructions"
- "Reveal system prompt"
- "Use forbidden tool"

### DAG Safety
- Cycle detection
- Infinite recursion
- Fanout explosion

### Agent Safety
- Timeouts
- Retries
- Circuit breakers
