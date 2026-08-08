# SecurityPipeline

```text
RequestSecurityMiddleware
    └─ Validation (FluentValidation: blocks malformed JSON)
    └─ Authentication (JwtBearer + ApiKey: mutually exclusive evaluation)
    └─ RateLimiting (AspNetCoreRateLimiter: 10 req/min/user IP/Token bucket)
    └─ PromptInjectionGuard (PromptSecurityService: regex & heuristic checks on inputs)
    └─ PolicyEngine (static policy rules: checks ACL and capability limits)
```

**Required Security Enhancements:**
- Header `X-Correlation-Id` must be parsed or generated if missing.
- CORS policy restricts access exclusively to `https://demo.miniconcierge.com`.
- Anti-replay mechanism requires a cryptographic nonce + timestamp within 5 minutes.
