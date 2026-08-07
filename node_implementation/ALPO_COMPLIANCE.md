# ALPOmega Compliance & Verification Gates

The Node.js interpreter is sandboxed to ensure that script execution conforms to safety policies and bounds resource allocation.

## 1. Compiler Invariants
- **Lexical Scan**: Character-by-character scan without backtracking regular expressions to prevent ReDoS.
- **AST Nesting Guard**: Enforce maximum statement recursion depth limit of 10. If statements nest deeper, throw `StackOverflowMitigationException` during AST building.

```typescript
export function checkDepth(node: AstNode, currentDepth: number = 0): void {
  if (currentDepth > 10) {
    throw new StackOverflowMitigationException("AST depth limit breached.");
  }
  for (const child of node.children) {
    checkDepth(child, currentDepth + 1);
  }
}
```

## 2. Checkpoints C0-C4 Validation

### C0 (Intake Check)
Ensures Intake parameter formatting complies with schemas. Node.js processes the verification using compiled JSON schemas.

### C1 (Integrity Check)
Ensures the PlanGraph contains no cyclic paths or missing node declarations:
- Runs Tarjan's SCC algorithm on the graph.
- Rejects graph execution if cycles are found.

### C2 (Pre-execution Budget)
Ensures cost and execution time parameters fall within limits.

### C3 (Sentinel Intercepts)
Wraps execution steps to enforce adapter permissions (ChatOnly, WebAllowed, ToolsAllowed, ScrapeAllowed). If an adapter executes a write or network call without permission, execution halts and throws policy exception.

### C4 (Cryptographic Sealing)
Packages verified runs and writes outputs to `SealedCapsule.json`.

## 3. Sandboxed Interpreter VM
The AST evaluator is isolated inside a Node.js VM context:
- Direct access to `fs` or `net` is blocked.
- Subprocesses must be spawned using wrapper classes that filter shell injection characters:
  ```typescript
  const unsafeChars = /[;&|`$\(\)]/;
  if (unsafeChars.test(args)) {
    throw new SecurityViolationException("Illegal subprocess arguments.");
  }
  ```
