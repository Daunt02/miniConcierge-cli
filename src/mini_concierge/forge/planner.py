from __future__ import annotations

import time

from .adapter_contract import ForgeAdapter
from .hash_utils import canonical_hash
from .registry import artifact_registry
from .types import ArtifactBuildPlan, ArtifactSpec

PIPELINE = ["intake","spec","plan","govern","prepare","build","materialize","verify","package","receipt","seal"]

class ForgePlanner:
    def plan(self, spec: ArtifactSpec, adapter: ForgeAdapter) -> ArtifactBuildPlan:
        artifact_registry.assert_supported(spec.type, spec.format)
        deterministic = adapter.capability.determinism != "nondeterministic"
        plan_id = "plan-" + canonical_hash({"id": spec.id, "type": spec.type, "format": spec.format, "v": adapter.version, "h": adapter.schema_hash})[:16]
        return ArtifactBuildPlan(planId=plan_id, artifactSpec=spec, adapterId=adapter.id, adapterVersion=adapter.version, schemaHash=adapter.schema_hash, stages=list(PIPELINE), dependencies=[d.artifactId for d in spec.dependencies], deterministic=deterministic, estimatedCost=adapter.capability.costClass, createdAt=int(time.time()*1000))
    def order(self, specs: list[ArtifactSpec]) -> list[ArtifactSpec]:
        by_id: dict[str, ArtifactSpec]={s.id:s for s in specs}
        visited: set[str]=set()
        result: list[ArtifactSpec]=[]
        def visit(id_: str, stack: set[str]) -> None:
            if id_ in visited:
                return
            if id_ in stack:
                raise ValueError(f"Circular dependency {id_}")
            stack.add(id_)
            spec=by_id.get(id_)
            if spec:
                for dep in spec.dependencies:
                    if dep.artifactId in by_id:
                        visit(dep.artifactId, stack)
                visited.add(id_)
                result.append(spec)
            stack.remove(id_)
        for s in specs:
            visit(s.id, set())
        return result
