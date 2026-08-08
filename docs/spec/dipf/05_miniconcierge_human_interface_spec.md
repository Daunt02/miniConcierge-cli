# 05_miniconcierge_human_interface_spec.md
# miniConcierge – Human Intelligence Interface Specification
# Version: 1.0.0‑beta
# SPDX‑License‑Identifier: Apache‑2.0
# ----------------------------------------------------------------------
# 0.  Introduction
# ----------------------------------------------------------------------
`miniConcierge` is the **progressive‑disclosure façade** that presents
validated intelligence objects to end‑users (operators, analysts,
executives).  It is the *only* component that directly renders UI/UX
elements; all other subsystems emit machine‑readable artifacts.

> **Interface Axiom** – *Deliver the smallest, most actionable view first,
> then expand on demand*.

# 1.  Core Interaction Model
# ----------------------------------------------------------------------
The UI follows a **three‑stage state machine**:

```
[State]            --> [Trigger] --> [Next State]
-------------------------------------------------
CapsuleView       -- Expand --> DossierStream
DossierStream     -- ExploreGraph --> GraphView
GraphView         -- Collapse --> CapsuleView
```

*All state transitions are recorded in the `UserCognitiveState` object.*

## 1.1  UserCognitiveState Schema (JSON)
```json
{
  "$schema":"https://dipf.io/schemas/v1/user_cognitive_state.json",
  "SessionID":"urn:uuid:7e3f2b9d‑c1a0‑4d64‑a6e2‑5c9b8d7f1234",
  "UserID":"user‑42",
  "Roles":["operator","analyst"],
  "ReadingDepth":"CAPSULE | DOSSIER | GRAPH",
  "CurrentTopicID":"urn:uuid:3f2e4c9a‑b1d5‑4a7f‑a13d‑1e8f6c2d9b71",
  "InterestGraph":{"nodes":[],"edges":[]},
  "DecisionHistory":[
    {"action":"view_capsule","timestamp":"2026‑08‑07T04:27:11Z"},
    {"action":"expand","timestamp":"2026‑08‑07T04:27:45Z"}
  ],
  "Telemetry":{"latency_ms":null,"errors":[]}
}
```

*`ReadingDepth` is an enumeration that drives backend routing (capsule vs.
dossier).*

# 2.  API Surface (gRPC & SSE)
# ----------------------------------------------------------------------
## 2.1  gRPC Service (`miniConcierge.proto`)
```proto
syntax = "proto3";

package dipf.miniconcierge;

service MiniConcierge {
  // Subscribe to a topic; server streams capsule → dossier → graph updates.
  rpc Subscribe (SubscribeRequest) returns (stream UpdateMessage);
  // Request explicit expansion of a capsule.
  rpc Expand (ExpandRequest) returns (ExpandResponse);
  // Record user actions (analytics, intent).
  rpc RecordAction (ActionRecord) returns (Ack);
}

message SubscribeRequest {
  string user_id = 1;
  string intelligence_id = 2;   // optional, if omitted auto‑assign next priority
}
message UpdateMessage {
  oneof payload {
    DigestCapsule capsule = 1;
    Dossier dossier = 2;
    GraphUpdate graph = 3;
  }
}
message ExpandRequest {
  string intelligence_id = 1;
  string target = 2; // "DOSSIER" or "GRAPH"
}
message ExpandResponse {
  bool accepted = 1;
  string reason = 2;
}
message ActionRecord {
  string user_id = 1;
  string action = 2; // e.g., "CLICK_EXPAND", "NAV_GRAPH_NODE"
  string target_id = 3;
  int64 timestamp_ms = 4;
}
message Ack { bool ok = 1; }
message DigestCapsule { /* same schema as in doc01 */ }
message Dossier { /* same schema as in doc01 */ }
message GraphUpdate {
  string graph_id = 1;
  bytes payload = 2; // protobuf-encoded graph diff
}
```

*All RPCs are **idempotent**; `Expand` will succeed only if SENTINEL
validation for the target resolution passes.*

## 2.2  Server‑Sent‑Events (SSE) Fallback
*Endpoint:* `GET /api/v1/stream/{session_id}`  
*Content‑Type:* `text/event-stream`  
*Payload* – JSON lines prefixed with `event:`.  Used for browsers that cannot
open gRPC websockets.

# 3.  Presentation Layer
# ----------------------------------------------------------------------
## 3.1  DigestCapsule UI Component (React)
```tsx
export const CapsuleCard = ({capsule}: {capsule: DigestCapsule}) => {
  const [expanded, setExpanded] = useState(false);
  return (
    <Card className="capsule-card">
      <CardHeader title={capsule.Topic} subtitle={new Date(capsule.Timestamp).toLocaleString()} />
      <CardContent>
        <Typography variant="body2" color="textSecondary">
          {capsule.BLUF}
        </Typography>
        <Box mt={2}>
          {capsule.SignalStack.Event && <InfoLine label="Event"   value={capsule.SignalStack.Event} />}
          {capsule.SignalStack.Evidence && <InfoLine label="Evidence" value={capsule.SignalStack.Evidence.join(', ')} />}
          {capsule.SignalStack.Impact && <InfoLine label="Impact"   value={capsule.SignalStack.Impact} />}
          {capsule.SignalStack.Action && <InfoLine label="Action"   value={capsule.SignalStack.Action} />}
        </Box>
        <Button variant="outlined" color="primary"
                onClick={() => setExpanded(true)}
                disabled={expanded}>
          Expand to Full Dossier
        </Button>
      </CardContent>
    </Card>
  );
};
```

*Styling follows the **glassmorphism** token set defined in `ui_design.tokens.json`.*
*The button triggers a `miniConcierge.Expand` gRPC call.*

## 3.2  Dossier Streaming UI
* Utilises **React Suspense** + **WebSocket** to render sections as they
  arrive (`SectionHeader`, `SectionBody`).  
* Each section carries a **progress bar** indicating remaining latency
  (target ≤ 120 ms per section).  

```tsx
export const DossierViewer = ({dossierId}: {dossierId: string}) => {
  const [sections, setSections] = useState<Section[]>([]);
  useEffect(() => {
    const stream = subscribeToDossier(dossierId);
    stream.on('section', sec => setSections(prev => [...prev, sec]));
    return () => stream.close();
  }, [dossierId]);
  return (
    <Stack spacing={3}>
      {sections.map(s => <SectionComponent key={s.id} data={s} />)}
    </Stack>
  );
};
```

## 3.3  Interactive Graph View (Three.js)
* Nodes are rendered as **sphere meshes** with color encoding confidence.  
* Edge thickness encodes causal strength.  
* Hover tooltip displays claim citation and confidence.  

```js
function initGraph(graphData) {
  const scene = new THREE.Scene();
  const material = new THREE.MeshStandardMaterial({color: 0x00aaff, transparent:true, opacity:0.8});
  graphData.nodes.forEach(node => {
    const sphere = new THREE.Mesh(new THREE.SphereGeometry(0.5, 16, 16), material);
    sphere.position.set(node.x, node.y, node.z);
    sphere.userData = node;
    scene.add(sphere);
  });
  // Edge creation omitted for brevity
}
```

# 4.  Progressive Disclosure Protocol
# ----------------------------------------------------------------------
### 4.1  Step 1 – Capsule Delivery
1. `miniConcierge` receives a `SubscribeRequest`.  
2. It queries **CabDriver** for the *capsule* artifact (cached).  
3. The capsule is streamed via gRPC **once**; the client caches it locally.  

### 4.2  Step 2 – Dossier Materialisation
1. User clicks **Expand** → `ExpandRequest` sent.  
2. SENTINEL validates `C0‑C4` for the dossier and issues a **signed token** (`DossierAccessToken`).  
3. CabDriver routes the request to the **miniSLM** rendering cluster.  
4. Server streams **section‑by‑section** updates; each section is signed with the token.  

### 4.3  Step 3 – Graph Interaction
1. User selects **Explore Graph** → UI issues `ExpandRequest(target="GRAPH")`.  
2. CabDriver forwards to **miniHDC** which provides the **ContextGraph** hyper‑vector.  
3. The graph is rendered client‑side; live telemetry overlays (SENTINEL alerts) are pushed via SSE.

# 5.  Cognitive State & Personalisation
# ----------------------------------------------------------------------
*The system tailors the **reading depth** based on the user’s historic
interaction pattern.*

## 5.1  Scoring Function (`DepthScore`)
```
DepthScore = α·EngagementScore + β·RoleWeight + γ·RecencyWeight
α=0.5, β=0.3, γ=0.2
```
* `EngagementScore` – number of **expand** actions per topic.  
* `RoleWeight` – `executive=0.2`, `analyst=0.6`, `operator=0.8`.  
* `RecencyWeight` – inverse days since last view.

If `DepthScore ≥ 0.7` the UI **pre‑emptively** streams the dossier while
showing a placeholder spinner, reducing perceived latency.

# 6.  Security & Auditing
# ----------------------------------------------------------------------
| Aspect          | Mechanism |
|-----------------|-----------|
| **Authentication** | OAuth2 Bearer token (JWT) with `aud=miniConcierge`. |
| **Authorization**  | RBAC checks against `UserCognitiveState.Roles`. |
| **Transport**       | gRPC‑TLS 1.3 with mutual certs; SSE over HTTPS. |
| **Audit Log**       | Append‑only log entry per UI event, signed with HMAC‑SHA‑256. |
| **Privacy**         | No PII stored inside `DigestCapsule`; only the `UserID` in telemetry. |

# 7.  Performance SLA
# ----------------------------------------------------------------------
| Metric                     | Target (95‑th) |
|----------------------------|----------------|
| Capsule round‑trip latency | ≤ 150 ms |
| Dossier first‑section latency | ≤ 180 ms |
| Graph initial render time  | ≤ 250 ms |
| Concurrent sessions per node| 3 000 |
| UI error rate              | < 0.2 % (client‑side) |

# 8.  Testing Strategy
# ----------------------------------------------------------------------
* **Unit Tests** – React component snapshot tests, gRPC stub verification.  
* **Integration Tests** – End‑to‑end flow using a local CabDriver mesh; asserts
  that a capsule expands to a dossier with matching `IntelligenceID`.  
* **Load Tests** – Locust script simulating 10 k concurrent users; monitors
  latency, CPU, memory.  
* **Security Tests** – OWASP ZAP scanning for XSS, CSRF, token leakage.

# 9.  Deployment & Ops
# ----------------------------------------------------------------------
* **Helm Chart** – `charts/mini-concierge/values.yaml` defines replica count,
  resource limits (`cpu: "500m"`, `memory: "256Mi"`), and secret mounts.  
* **Canary Release** – New UI versions are rolled out to `10 %` of sessions,
  health‑checked by `SENTINEL` before full promotion.  
* **Observability** – Prometheus metrics (`mini_concierge_requests_total`,
  `mini_concierge_latency_seconds`) exported via `/metrics`.  

# 10.  Future Enhancements (Roadmap)
# ----------------------------------------------------------------------
* **Voice‑Driven Interaction** – Add speech‑to‑text front‑end, re‑use
  `miniSLM` for spoken explanations.  
* **Adaptive Summarisation** – Machine‑learned paragraph shortening based on
  user‑specific reading speed metrics.  
* **Collaborative Workspace** – Allow multiple users to annotate the same
  dossier in real time (CRDT‑based sync).  

---  
*End of 05_miniconcierge_human_interface_spec.md*  
