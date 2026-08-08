# ALPω Layer 1: Lexical Grammar, EBNF Syntax & AIR Schema

## 1. Unicode & Source Representation
- **Encoding:** UTF-8 mandatory. BOM (`U+FEFF`) is strictly forbidden (`E-LEX-001`).
- **Normalization:** NFC canonical form enforced prior to lexing.
- **Whitespace & Newlines:** Space (`U+0020`), Tab (`U+0009`), Line Feed (`U+000A`). Carriage Return (`U+000D`) is prohibited (`E-LEX-002`).

## 2. The 8 Lexical Families & Token Classes
1. **`S_SYMBOL`:** Prefix/infix sigils (`⊙`, `∇`, `⊕`, `⨂`, `⟨⟩`, `±`, `->`, `::`, `$`, `@`).
2. **`O_OPERATOR`:** Verbs (`emit`, `dig`, `clock`, `op`, `normalize`, `bind`, `bundle`, `project`).
3. **`D_DATATYPE`:** Core types (`ISO8601Z`, `SHA256`, `INT`, `FLOAT`, `STRING`, `BOOL`, `HDC_VEC`).
4. **`P_POLICY`:** Security controls (`ALLOW`, `DENY`, `denybydefault`, `noselfsend`, `policy_stack`).
5. **`F_FLOW`:** Control verbs (`pack_publish`, `hvm_execute`, `ledger_verify`, `createapp`, `seal`, `replay`).
6. **`M_METRIC`:** Observables (`stability`, `fairness`, `drift`, `coherence`, `entropy`, `latency`).
7. **`R_RESOURCE`:** Substrate resources (`BIDPOOL`, `REPUTATION_VEC`, `HDC_ARCHIVE`, `STATE_STORE`, `WORM_VAULT`).
8. **`L_LABEL`:** Checkpoints (`A0`, `P0`, `Q0`, `C0`, `C1`, `C2`, `C3`, `C4`, `SEED`, `VEC_DIM`).

## 3. Formal EBNF Grammar
```ebnf
<program>          ::= <header> <module_decl> <EOF>
<header>           ::= "[" "ALPΩ" "v" <version_string> "]"
<module_decl>      ::= "MODULE" <identifier> "{" <statement_list> "}"
<dag_decl>         ::= "DAG" <identifier> "{" <node_list> <edge_list>? "}"
<node_decl>        ::= "NODE" <identifier> ":" <type_id> "{" <effect_block>? <exec_block> "}"
<type_id>          ::= "DETERMINISTIC" | "STOCHASTIC"
<effect_block>     ::= "EFFECTS" "[" <effect_type> ("," <effect_type>)* "]"
<effect_type>      ::= "READ" | "WRITE" | "TRANSACT" | "EMIT"
<exec_block>       ::= "EXEC" "{" <exec_statement>+ "}"
<intrinsic_call>   ::= "⊙" <identifier> "(" <arg_list>? ")" ";"
<measure_call>     ::= "∇" <identifier> <comparison_op> <literal> ";"
```

## 4. Layer 2: Deterministic Graph IR (AIR) Node Record
```typescript
record AIRNode {
  id: Hash256,
  op: AIROpcode,
  inputs: List<Hash256>,
  expected_type: Type,
  effect_mask: BitFlags<Effect>,
  capabilities_required: List<CapabilityID>,
  proof_hash: Hash256
}
```
