# miniConcierge Node.js & TypeScript Implementation

Welcome to the Node.js and TypeScript implementation specification of the **miniConcierge** monorepo ecosystem. This documentation set maps out the end-to-end production pipeline, data flows, and code structures of the Node-native system.

## Workspace Layout
The codebase is structured as an npm workspaces monorepo:
```
miniConcierge-workspace/
├── package.json                           # Workspace declarations
├── tsconfig.json                          # Compilation paths sync
├── packages/
│   ├── cli/                               # Commander CLI Tool
│   ├── core/                              # State, Hashing, Vault, Sentinel
│   ├── alpomega/                          # Lexer, Parser, AST Interpreter
│   └── frontend/                          # Vue 3 Operator Cockpit
└── docs/
    └── node_implementation/               # Architecture & Specifications Docs
```

## Setup & Bootstrap
To install all workspaces dependencies and link subpackages:
```bash
npm run bootstrap
```

## Subpackage Scripts
- `npm run build`: Compile TypeScript classes in all workspaces.
- `npm run test`: Execute Jest spec validations across all backend code.
- `npm run test:e2e`: Spin up Cypress test runner on the visual front-end.
- `npm run lint`: Enforce ESLint constraints on Typescript and Vue code.
