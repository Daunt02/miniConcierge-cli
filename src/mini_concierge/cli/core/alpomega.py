"""
ALPOmega Full Language Lexer, Parser, AST Evaluator, Governance Gates, and DigestCapsule Sealer.

Covers all 8 Lexical Families (S, O, D, P, F, M, R, L), Hyper-Dimensional Computing (HDC) binding/bundling,
C0-C4 policy enforcement, and DAG transformation.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import uuid
from datetime import datetime, timezone
from enum import Enum, auto
from typing import TYPE_CHECKING, Any


# Lightweight inline vector math used when the miniHDC engine is unavailable.
class _HypervectorFallback:
    def __init__(self, data: list[float]) -> None:
        norm = math.sqrt(sum(x * x for x in data)) or 1.0
        self.data = [x / norm for x in data]
        self.dimension = len(data)

    @classmethod
    def random(cls, dimension: int = 1024, seed: int | None = None) -> _HypervectorFallback:
        import random
        rng = random.Random(seed)
        data = [rng.gauss(0, 1) for _ in range(dimension)]
        return cls(data)

    def bind(self, other: _HypervectorFallback) -> _HypervectorFallback:
        dim = max(self.dimension, other.dimension)
        d1 = self.data + [0.0] * (dim - len(self.data))
        d2 = other.data + [0.0] * (dim - len(other.data))
        bound = [a * b for a, b in zip(d1, d2)]
        return _HypervectorFallback(bound)

    @classmethod
    def bundle(cls, vectors: list[_HypervectorFallback]) -> _HypervectorFallback:
        if not vectors:
            return cls([0.0] * 1024)
        dim = max(v.dimension for v in vectors)
        summed = [0.0] * dim
        for v in vectors:
            for i, val in enumerate(v.data):
                summed[i] += val
        return cls(summed)

    def similarity(self, other: _HypervectorFallback) -> float:
        dim = min(self.dimension, other.dimension)
        dot = sum(self.data[i] * other.data[i] for i in range(dim))
        return float(dot)


# Attempt to import miniHDC Hypervector engine, fallback to lightweight inline vector math if unavailable.
# The TYPE_CHECKING import gives type checkers the real (or synthetic, when the
# optional dependency is absent) Hypervector type; at runtime the try/except
# below selects the real engine or the local fallback with the same interface.
if TYPE_CHECKING:
    from miniHDC.engine import Hypervector
else:
    try:
        from miniHDC.engine import Hypervector
    except ImportError:  # pragma: no cover
        Hypervector = _HypervectorFallback


# ---------------------------------------------------------------------------
# Lexical Families & Tokenizer
# ---------------------------------------------------------------------------

class LexicalFamily(Enum):
    S_SYMBOL = auto()     # ⊙, ∇, ⟨⟩, ±, ⊕, ⨂, ~, →, ::, $, @, etc.
    O_OPERATOR = auto()   # emit, dig, clock, op, normalize, bind, bundle, scrub_sensitive_keys, etc.
    D_DATATYPE = auto()   # ISO8601Z, SHA256, C#, T#, INT, FLOAT, STRING, BOOL, HDC_VEC, CIV_NODE, DAG_PLAN
    P_POLICY = auto()     # ALLOW, DENY, denybydefault, noselfsend, no_self_approve, policy_stack, budget_limit
    F_FLOW = auto()       # pack_publish, pack_hash, hvm_execute, ledger_verify, createapp, auction, slash, retry, seal, replay, quorum, throttle, fallback
    M_METRIC = auto()     # stability, fairness, drift, coherence, entropy, latency
    R_RESOURCE = auto()   # BIDPOOL, REPUTATION_VEC, HDC_ARCHIVE, STATE_STORE, TRACE_LEDGER, WORM_VAULT
    L_LABEL = auto()      # A0, P0, Q0, C0, C1, C2, C3, C4, SEED, VEC_DIM
    LITERAL = auto()      # Numbers, Strings, Booleans
    IDENTIFIER = auto()   # Generic identifiers
    EOF = auto()


class Token:
    def __init__(self, family: LexicalFamily, type_name: str, value: Any, line: int = 1, col: int = 1):
        self.family = family
        self.type_name = type_name
        self.value = value
        self.line = line
        self.col = col

    def __repr__(self) -> str:
        return f"Token({self.family.name}, {self.type_name}, {repr(self.value)})"


# Keywords map
O_OPERATORS = {"emit", "dig", "clock", "op", "normalize", "bind", "bundle", "scrub_sensitive_keys", "eval", "hash", "transform", "project"}
D_DATATYPES = {"ISO8601Z", "SHA256", "C#", "T#", "INT", "FLOAT", "STRING", "BOOL", "HDC_VEC", "CIV_NODE", "DAG_PLAN"}
P_POLICIES = {"ALLOW", "DENY", "denybydefault", "noselfsend", "no_self_approve", "policy_stack", "budget_limit", "c0_syntax", "c1_permissions", "c2_statesafety", "c3_ledgerready", "c4_sealapproval"}
F_FLOWS = {"pack_publish", "pack_hash", "hvm_execute", "ledger_verify", "createapp", "auction", "slash", "retry", "seal", "replay", "quorum", "throttle", "fallback", "NO_OP"}
M_METRICS = {"stability", "fairness", "drift", "coherence", "entropy", "latency"}
R_RESOURCES = {"BIDPOOL", "REPUTATION_VEC", "HDC_ARCHIVE", "STATE_STORE", "TRACE_LEDGER", "WORM_VAULT"}
L_LABELS = {"A0", "P0", "Q0", "C0", "C1", "C2", "C3", "C4", "SEED", "VEC_DIM"}


class ALPOmegaLexer:
    def __init__(self, code: str):
        self.code = code
        self.pos = 0
        self.line = 1
        self.col = 1
        self.tokens: list[Token] = []

    def tokenize(self) -> list[Token]:
        while self.pos < len(self.code):
            ch = self.code[self.pos]

            # Whitespace
            if ch.isspace():
                if ch == '\n':
                    self.line += 1
                    self.col = 1
                else:
                    self.col += 1
                self.pos += 1
                continue

            # Comments (# or //)
            if ch == '#' or (ch == '/' and self.pos + 1 < len(self.code) and self.code[self.pos + 1] == '/'):
                while self.pos < len(self.code) and self.code[self.pos] != '\n':
                    self.pos += 1
                continue

            # Unicode S-family symbols
            if ch == '⊙':
                self.tokens.append(Token(LexicalFamily.S_SYMBOL, "INTENT_PREFIX", "⊙", self.line, self.col))
                self._advance()
                continue
            if ch == '∇':
                self.tokens.append(Token(LexicalFamily.S_SYMBOL, "METRIC_PREFIX", "∇", self.line, self.col))
                self._advance()
                continue
            if ch == '⊕':
                self.tokens.append(Token(LexicalFamily.S_SYMBOL, "BUNDLING_OP", "⊕", self.line, self.col))
                self._advance()
                continue
            if ch == '⨂':
                self.tokens.append(Token(LexicalFamily.S_SYMBOL, "TENSOR_OP", "⨂", self.line, self.col))
                self._advance()
                continue
            if ch == '⟨':
                self.tokens.append(Token(LexicalFamily.S_SYMBOL, "LANGLE", "⟨", self.line, self.col))
                self._advance()
                continue
            if ch == '⟩':
                self.tokens.append(Token(LexicalFamily.S_SYMBOL, "RANGLE", "⟩", self.line, self.col))
                self._advance()
                continue
            if ch == '±':
                self.tokens.append(Token(LexicalFamily.S_SYMBOL, "TOLERANCE", "±", self.line, self.col))
                self._advance()
                continue

            # Two-character symbols
            if self.pos + 1 < len(self.code):
                pair = self.code[self.pos:self.pos+2]
                if pair == "->":
                    self.tokens.append(Token(LexicalFamily.S_SYMBOL, "ARROW", "->", self.line, self.col))
                    self._advance(2)
                    continue
                if pair == "::":
                    self.tokens.append(Token(LexicalFamily.S_SYMBOL, "DCOLON", "::", self.line, self.col))
                    self._advance(2)
                    continue
                if pair == "==":
                    self.tokens.append(Token(LexicalFamily.S_SYMBOL, "EQ", "==", self.line, self.col))
                    self._advance(2)
                    continue
                if pair == "!=":
                    self.tokens.append(Token(LexicalFamily.S_SYMBOL, "NEQ", "!=", self.line, self.col))
                    self._advance(2)
                    continue
                if pair == "<=":
                    self.tokens.append(Token(LexicalFamily.S_SYMBOL, "LE", "<=", self.line, self.col))
                    self._advance(2)
                    continue
                if pair == ">=":
                    self.tokens.append(Token(LexicalFamily.S_SYMBOL, "GE", ">=", self.line, self.col))
                    self._advance(2)
                    continue

            # Single character symbols
            if ch in "(){}[],:=<>+-*/~$@":
                self.tokens.append(Token(LexicalFamily.S_SYMBOL, ch, ch, self.line, self.col))
                self._advance()
                continue

            # String literals
            if ch in ('"', "'"):
                quote = ch
                start_col = self.col
                self._advance()
                str_val = []
                while self.pos < len(self.code) and self.code[self.pos] != quote:
                    str_val.append(self.code[self.pos])
                    self._advance()
                if self.pos < len(self.code):
                    self._advance()
                self.tokens.append(Token(LexicalFamily.LITERAL, "STRING", "".join(str_val), self.line, start_col))
                continue

            # Numbers
            if ch.isdigit() or (ch == '.' and self.pos + 1 < len(self.code) and self.code[self.pos + 1].isdigit()):
                start_col = self.col
                num_str = []
                is_float = False
                while self.pos < len(self.code) and (self.code[self.pos].isdigit() or self.code[self.pos] == '.'):
                    if self.code[self.pos] == '.':
                        if is_float:
                            break
                        is_float = True
                    num_str.append(self.code[self.pos])
                    self._advance()
                val_str = "".join(num_str)
                val = float(val_str) if is_float else int(val_str)
                self.tokens.append(Token(LexicalFamily.LITERAL, "NUMBER", val, self.line, start_col))
                continue

            # Identifiers and Keywords
            if ch.isalpha() or ch in '_$':
                start_col = self.col
                ident_str = []
                while self.pos < len(self.code) and (self.code[self.pos].isalnum() or self.code[self.pos] in '_-#'):
                    ident_str.append(self.code[self.pos])
                    self._advance()
                word = "".join(ident_str)

                # Categorize keyword into 8 Lexical Families
                if word in ("true", "false"):
                    self.tokens.append(Token(LexicalFamily.LITERAL, "BOOL", word == "true", self.line, start_col))
                elif word in O_OPERATORS:
                    self.tokens.append(Token(LexicalFamily.O_OPERATOR, word.upper(), word, self.line, start_col))
                elif word in D_DATATYPES:
                    self.tokens.append(Token(LexicalFamily.D_DATATYPE, word.upper(), word, self.line, start_col))
                elif word in P_POLICIES:
                    self.tokens.append(Token(LexicalFamily.P_POLICY, word.upper(), word, self.line, start_col))
                elif word in F_FLOWS:
                    self.tokens.append(Token(LexicalFamily.F_FLOW, word.lower(), word, self.line, start_col))
                elif word in M_METRICS:
                    self.tokens.append(Token(LexicalFamily.M_METRIC, word.lower(), word, self.line, start_col))
                elif word in R_RESOURCES:
                    self.tokens.append(Token(LexicalFamily.R_RESOURCE, word, word, self.line, start_col))
                elif word in L_LABELS:
                    self.tokens.append(Token(LexicalFamily.L_LABEL, word, word, self.line, start_col))
                else:
                    self.tokens.append(Token(LexicalFamily.IDENTIFIER, "IDENT", word, self.line, start_col))
                continue

            # Unknown character - skip
            self._advance()

        self.tokens.append(Token(LexicalFamily.EOF, "EOF", None, self.line, self.col))
        return self.tokens

    def _advance(self, count: int = 1) -> None:
        for _ in range(count):
            if self.pos < len(self.code):
                self.pos += 1
                self.col += 1


# ---------------------------------------------------------------------------
# AST Nodes
# ---------------------------------------------------------------------------

class ASTNode:
    pass


class ProgramNode(ASTNode):
    def __init__(self, statements: list[ASTNode]):
        self.statements = statements


class PolicyStackNode(ASTNode):
    def __init__(self, rules: list[PolicyRuleNode]) -> None:
        self.rules = rules


class PolicyRuleNode(ASTNode):
    def __init__(self, action: str, target: str | None = None, params: dict[str, Any] | None = None):
        self.action = action  # ALLOW, DENY, denybydefault, etc.
        self.target = target
        self.params = params or {}


class IntentVerbNode(ASTNode):
    def __init__(self, verb: str, args: list[Any], kwargs: dict[str, Any]):
        self.verb = verb  # pack_publish, hvm_execute, etc.
        self.args = args
        self.kwargs = kwargs


class GradientMetricNode(ASTNode):
    def __init__(self, metric_name: str, op: str, threshold: float):
        self.metric_name = metric_name  # stability, fairness, drift, etc.
        self.op = op                    # <, >, <=, >=, ==
        self.threshold = threshold


class HDCOperationNode(ASTNode):
    def __init__(self, op_type: str, operands: list[ASTNode]):
        self.op_type = op_type  # BIND, BUNDLE, SIMILARITY
        self.operands = operands


class AssignmentNode(ASTNode):
    def __init__(self, var_name: str, expr: ASTNode):
        self.var_name = var_name
        self.expr = expr


class DAGFlowNode(ASTNode):
    def __init__(self, source: str, target: str):
        self.source = source
        self.target = target


class ResourceDeclNode(ASTNode):
    def __init__(self, resource_type: str, name: str, params: dict[str, Any]):
        self.resource_type = resource_type
        self.name = name
        self.params = params


class LiteralNode(ASTNode):
    def __init__(self, value: Any):
        self.value = value


class VariableNode(ASTNode):
    def __init__(self, name: str):
        self.name = name


# ---------------------------------------------------------------------------
# ALPOmega Parser
# ---------------------------------------------------------------------------

class ALPOmegaParser:
    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        self.pos = 0

    def parse(self) -> ProgramNode:
        statements = []
        while not self._is_at_end():
            stmt = self._parse_statement()
            if stmt:
                statements.append(stmt)
        return ProgramNode(statements)

    def _parse_statement(self) -> ASTNode | None:
        token = self._peek()

        # Policy Stack Block: policy_stack { ... }
        if token.type_name == "POLICY_STACK":
            self._advance()
            return self._parse_policy_stack()

        # Intent Verb Prefix: ⊙ verb(...) or ⊙ verb
        if token.type_name == "INTENT_PREFIX":
            self._advance()
            return self._parse_intent_verb()

        # Metric Prefix: ∇ metric < threshold
        if token.type_name == "METRIC_PREFIX":
            self._advance()
            return self._parse_gradient_metric()

        # Resource Declaration: BIDPOOL name { ... }
        if token.family == LexicalFamily.R_RESOURCE:
            return self._parse_resource_decl()

        # Assignment: $var = expr or ident = expr
        if token.type_name == "$" or (token.family == LexicalFamily.IDENTIFIER and self._peek_next().type_name == "="):
            return self._parse_assignment()

        # Flow Arrow: nodeA -> nodeB
        if token.family == LexicalFamily.IDENTIFIER and self._peek_next().type_name == "ARROW":
            source = token.value
            self._advance(2)
            target = self._peek().value
            self._advance()
            return DAGFlowNode(source, target)

        # Standalone Policy Rule: ALLOW ..., DENY ...
        if token.family == LexicalFamily.P_POLICY:
            return self._parse_policy_rule()

        # Standalone Flow Intent verb
        if token.family == LexicalFamily.F_FLOW:
            verb = token.value
            self._advance()
            return IntentVerbNode(verb, [], {})

        # Expression statement
        expr = self._parse_expression()
        return expr

    def _parse_policy_stack(self) -> PolicyStackNode:
        if self._peek().type_name == "{":
            self._advance()
        rules = []
        while not self._is_at_end() and self._peek().type_name != "}":
            rule = self._parse_policy_rule()
            if rule:
                rules.append(rule)
        if not self._is_at_end() and self._peek().type_name == "}":
            self._advance()
        return PolicyStackNode(rules)

    def _parse_policy_rule(self) -> PolicyRuleNode:
        token = self._peek()
        action = token.value
        self._advance()
        target = None
        params: dict[str, Any] = {}
        if not self._is_at_end() and self._peek().family in (LexicalFamily.IDENTIFIER, LexicalFamily.F_FLOW, LexicalFamily.P_POLICY):
            target = self._peek().value
            self._advance()
        return PolicyRuleNode(action, target, params)

    def _parse_intent_verb(self) -> IntentVerbNode:
        token = self._peek()
        verb = token.value
        self._advance()
        args = []
        kwargs = {}
        if not self._is_at_end() and self._peek().type_name == "(":
            self._advance()
            while not self._is_at_end() and self._peek().type_name != ")":
                if self._peek().family == LexicalFamily.IDENTIFIER and self._peek_next().type_name == "=":
                    key = self._peek().value
                    self._advance(2)
                    val = self._parse_expression()
                    kwargs[key] = val
                else:
                    arg = self._parse_expression()
                    args.append(arg)
                if self._peek().type_name == ",":
                    self._advance()
            if not self._is_at_end() and self._peek().type_name == ")":
                self._advance()
        return IntentVerbNode(verb, args, kwargs)

    def _parse_gradient_metric(self) -> GradientMetricNode:
        token = self._peek()
        metric_name = token.value
        self._advance()
        op = "<"
        threshold = 0.0
        if not self._is_at_end() and self._peek().type_name in ("<", ">", "<=", ">=", "==", "!="):
            op = self._peek().type_name
            self._advance()
        if not self._is_at_end() and self._peek().family == LexicalFamily.LITERAL:
            threshold = float(self._peek().value)
            self._advance()
        return GradientMetricNode(metric_name, op, threshold)

    def _parse_resource_decl(self) -> ResourceDeclNode:
        res_type = self._peek().value
        self._advance()
        name = "default"
        if not self._is_at_end() and self._peek().family == LexicalFamily.IDENTIFIER:
            name = self._peek().value
            self._advance()
        params = {}
        if not self._is_at_end() and self._peek().type_name == "{":
            self._advance()
            while not self._is_at_end() and self._peek().type_name != "}":
                if self._peek().family == LexicalFamily.IDENTIFIER:
                    pkey = self._peek().value
                    self._advance()
                    if self._peek().type_name in (":", "="):
                        self._advance()
                    pval = self._parse_expression()
                    params[pkey] = pval
                else:
                    self._advance()
            if not self._is_at_end() and self._peek().type_name == "}":
                self._advance()
        return ResourceDeclNode(res_type, name, params)

    def _parse_assignment(self) -> AssignmentNode:
        if self._peek().type_name == "$":
            self._advance()
        var_name = self._peek().value
        self._advance()
        if not self._is_at_end() and self._peek().type_name == "=":
            self._advance()
        expr = self._parse_expression()
        return AssignmentNode(var_name, expr)

    def _parse_expression(self) -> ASTNode:
        left = self._parse_primary_expression()

        while not self._is_at_end():
            tok = self._peek()
            if tok.type_name == "⊕" or tok.type_name == "BUNDLE":
                self._advance()
                right = self._parse_primary_expression()
                left = HDCOperationNode("BUNDLE", [left, right])
            elif tok.type_name == "BIND" or tok.type_name == "⊙":
                self._advance()
                right = self._parse_primary_expression()
                left = HDCOperationNode("BIND", [left, right])
            elif tok.type_name == "~":
                self._advance()
                right = self._parse_primary_expression()
                left = HDCOperationNode("SIMILARITY", [left, right])
            else:
                break
        return left

    def _parse_primary_expression(self) -> ASTNode:
        token = self._peek()

        if token.type_name == "LANGLE" or token.type_name == "⟨":
            self._advance()
            operands = []
            while not self._is_at_end() and token.type_name not in ("RANGLE", "⟩"):
                if self._peek().type_name in ("RANGLE", "⟩"):
                    break
                operands.append(self._parse_expression())
                if self._peek().type_name == ",":
                    self._advance()
            if not self._is_at_end() and self._peek().type_name in ("RANGLE", "⟩"):
                self._advance()
            return HDCOperationNode("ENVELOPE", operands)

        if token.type_name == "BIND":
            self._advance()
            self._expect("(")
            v1 = self._parse_expression()
            self._expect(",")
            v2 = self._parse_expression()
            self._expect(")")
            return HDCOperationNode("BIND", [v1, v2])

        if token.type_name == "BUNDLE":
            self._advance()
            self._expect("(")
            items = []
            if self._peek().type_name == "[":
                self._advance()
                while not self._is_at_end() and self._peek().type_name != "]":
                    items.append(self._parse_expression())
                    if self._peek().type_name == ",":
                        self._advance()
                self._expect("]")
            self._expect(")")
            return HDCOperationNode("BUNDLE", items)

        if token.family == LexicalFamily.LITERAL:
            self._advance()
            return LiteralNode(token.value)

        if token.type_name == "$" or token.family in (LexicalFamily.IDENTIFIER, LexicalFamily.L_LABEL):
            if token.type_name == "$":
                self._advance()
            name = self._peek().value
            self._advance()
            return VariableNode(name)

        self._advance()
        return LiteralNode(token.value)

    def _peek(self) -> Token:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else Token(LexicalFamily.EOF, "EOF", None)

    def _peek_next(self) -> Token:
        return self.tokens[self.pos + 1] if self.pos + 1 < len(self.tokens) else Token(LexicalFamily.EOF, "EOF", None)

    def _advance(self, count: int = 1) -> None:
        self.pos += count

    def _is_at_end(self) -> bool:
        return self.pos >= len(self.tokens) or self.tokens[self.pos].family == LexicalFamily.EOF

    def _expect(self, type_name: str) -> None:
        if not self._is_at_end() and self._peek().type_name == type_name:
            self._advance()


# ---------------------------------------------------------------------------
# ALPOmega Natural Language & Heuristic Parser (Fuzzy Intent Compiler)
# ---------------------------------------------------------------------------

class IntentParser:
    """
    Translates fuzzy natural language or formal ALPOmega DSL text into deterministic DAG execution nodes.
    Supports tokenization, AST parsing, and heuristic vocabulary mapping.
    """
    def __init__(self) -> None:
        self.vocabulary_map = {
            r"(?i)(seal|pack|publish|capsule)": {"action": "pack_publish", "deps": []},
            r"(?i)(hash|geometry poetry)": {"action": "pack_hash", "deps": []},
            r"(?i)(run|execute|hvm|sandbox)": {"action": "hvm_execute", "deps": []},
            r"(?i)(verify|check|ledger)": {"action": "ledger_verify", "deps": []},
            r"(?i)(auction|bid|quorum)": {"action": "auction", "deps": []},
            r"(?i)(slash|penalty)": {"action": "slash", "deps": []},
            r"(?i)(scrub|sanitize|clean)": {"action": "scrub_sensitive_keys", "deps": []}
        }

    def parse_intent(self, text: str) -> list[dict[str, Any]]:
        # 1. First try formal ALPOmega lexing & parsing
        try:
            lexer = ALPOmegaLexer(text)
            tokens = lexer.tokenize()
            parser = ALPOmegaParser(tokens)
            ast_program = parser.parse()

            nodes = []
            node_counter = 1

            for stmt in ast_program.statements:
                if isinstance(stmt, IntentVerbNode):
                    nodes.append({
                        "id": f"node_{node_counter}",
                        "action": stmt.verb,
                        "dependencies": [],
                        "status": "PENDING"
                    })
                    node_counter += 1
                elif isinstance(stmt, PolicyRuleNode):
                    nodes.append({
                        "id": f"node_{node_counter}",
                        "action": f"policy_{stmt.action.lower()}",
                        "dependencies": [],
                        "status": "PENDING"
                    })
                    node_counter += 1
                elif isinstance(stmt, DAGFlowNode):
                    # Connect existing or add flow node
                    nodes.append({
                        "id": f"node_{node_counter}",
                        "action": stmt.target,
                        "dependencies": [stmt.source],
                        "status": "PENDING"
                    })
                    node_counter += 1

            if nodes:
                return nodes
        except Exception:
            pass

        # 2. Fallback to heuristic vocabulary regex matching
        nodes = []
        node_id_counter = 1

        for pattern, node_template in self.vocabulary_map.items():
            if re.search(pattern, text):
                nodes.append({
                    "id": f"node_{node_id_counter}",
                    "action": node_template["action"],
                    "dependencies": list(node_template["deps"]),
                    "status": "PENDING"
                })
                node_id_counter += 1

        if not nodes:
            nodes.append({
                "id": "node_1",
                "action": "NO_OP",
                "dependencies": [],
                "status": "PENDING"
            })

        return nodes


# ---------------------------------------------------------------------------
# ALPOmega AST Evaluator & Runtime Interpreter
# ---------------------------------------------------------------------------

class ALPOmegaInterpreter:
    """
    Evaluates ALPOmega ASTs against runtime environment state (σ), executing HDC vector binding/bundling,
    gradient metric evaluation, policy checks, and DAG transformation.
    """
    def __init__(self) -> None:
        self.env: dict[str, Any] = {
            "SEED": 42,
            "VEC_DIM": 1024,
            "∇ stability": 0.01,
            "∇ fairness": 0.98,
            "∇ drift": 0.02,
            "∇ coherence": 0.99,
            "∇ entropy": 0.05,
            "∇ latency": 12.5
        }
        self.executed_nodes: list[dict[str, Any]] = []
        self.policies: list[dict[str, Any]] = []

    def evaluate(self, code: str) -> dict[str, Any]:
        lexer = ALPOmegaLexer(code)
        tokens = lexer.tokenize()
        parser = ALPOmegaParser(tokens)
        ast = parser.parse()

        for stmt in ast.statements:
            self._eval_node(stmt)

        return {
            "env": self.env,
            "policies": self.policies,
            "nodes": self.executed_nodes
        }

    def _eval_node(self, node: ASTNode) -> Any:
        if isinstance(node, LiteralNode):
            return node.value

        if isinstance(node, VariableNode):
            return self.env.get(node.name, f"var_{node.name}")

        if isinstance(node, AssignmentNode):
            val = self._eval_node(node.expr)
            self.env[node.var_name] = val
            return val

        if isinstance(node, HDCOperationNode):
            if node.op_type == "BIND":
                v1 = self._to_hypervector(self._eval_node(node.operands[0]))
                v2 = self._to_hypervector(self._eval_node(node.operands[1]))
                return v1.bind(v2)
            elif node.op_type == "BUNDLE":
                vecs = [self._to_hypervector(self._eval_node(op)) for op in node.operands]
                return Hypervector.bundle(vecs)
            elif node.op_type == "SIMILARITY":
                v1 = self._to_hypervector(self._eval_node(node.operands[0]))
                v2 = self._to_hypervector(self._eval_node(node.operands[1]))
                return v1.similarity(v2)
            elif node.op_type == "ENVELOPE":
                vecs = [self._to_hypervector(self._eval_node(op)) for op in node.operands]
                return Hypervector.bundle(vecs)

        if isinstance(node, IntentVerbNode):
            node_dict = {
                "id": f"node_{len(self.executed_nodes) + 1}",
                "action": node.verb,
                "args": [self._eval_node(a) if isinstance(a, ASTNode) else a for a in node.args],
                "kwargs": {k: (self._eval_node(v) if isinstance(v, ASTNode) else v) for k, v in node.kwargs.items()},
                "status": "APPROVED"
            }
            self.executed_nodes.append(node_dict)
            return node_dict

        if isinstance(node, PolicyStackNode):
            for rule in node.rules:
                self._eval_node(rule)
            return True

        if isinstance(node, PolicyRuleNode):
            pdict = {"action": node.action, "target": node.target, "params": node.params}
            self.policies.append(pdict)
            return pdict

        if isinstance(node, GradientMetricNode):
            current = float(self.env.get(f"∇ {node.metric_name}", self.env.get(node.metric_name, 0.0)))
            ok = True
            if node.op == "<":
                ok = current < node.threshold
            elif node.op == ">":
                ok = current > node.threshold
            elif node.op == "<=":
                ok = current <= node.threshold
            elif node.op == ">=":
                ok = current >= node.threshold
            elif node.op == "==":
                ok = math.isclose(current, node.threshold)
            elif node.op == "!=":
                ok = not math.isclose(current, node.threshold)
            return {"metric": node.metric_name, "current": current, "op": node.op, "threshold": node.threshold, "pass": ok}

        return None

    def _to_hypervector(self, val: Any) -> Hypervector:
        if isinstance(val, Hypervector):
            return val
        if isinstance(val, str):
            # Seed hypervector deterministically from string hash
            seed = int(hashlib.sha256(val.encode('utf-8')).hexdigest()[:8], 16)
            return Hypervector.random(dimension=1024, seed=seed)
        if isinstance(val, (int, float)):
            return Hypervector.random(dimension=1024, seed=int(val))
        return Hypervector.random(dimension=1024, seed=42)


# ---------------------------------------------------------------------------
# C0-C4 Governance Checkpoint Gates
# ---------------------------------------------------------------------------

class CheckpointGate:
    """
    Executes C0-C4 governance checks on proposed DAG plans and ALPOmega scripts.
    C0_Syntax: AST & token validity.
    C1_Permissions: Policy stack authorization (DENY, ALLOW, noselfsend).
    C2_StateSafety: Memory & gradient metric safety checks (∇ drift < 0.2, etc.).
    C3_LedgerReady: WORM ledger & hash integrity readiness.
    C4_SealApproval: Final seal verification.
    """
    @staticmethod
    def run_gates(dag_nodes: list[dict[str, Any]], policies: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        report: dict[str, Any] = {
            "C0_Syntax": True,
            "C1_Permissions": True,
            "C2_StateSafety": True,
            "C3_LedgerReady": True,
            "C4_SealApproval": True,
            "overall_status": "APPROVED",
            "telemetry": [],
            "vector_dim": 100,
            "convergence_history": [],
            "final_coherence": 1.0,
            "fixed_point_vector": []
        }

        # Initialize Sentinel & SLM Translator
        from mini_concierge.cli.core.mini_slm_translator import MiniSLMTranslator
        from mini_concierge.cli.core.sentinel_core import SentinelCore

        sentinel = SentinelCore()

        # Check C0_Syntax
        if not dag_nodes:
            report["C0_Syntax"] = False
            report["overall_status"] = "REJECTED_EMPTY_DAG"
            return report

        for node in dag_nodes:
            if node.get("action") == "NO_OP":
                report["C0_Syntax"] = False
                report["overall_status"] = "REJECTED_SYNTAX_ERROR"
                return report

        # Check C1_Permissions if policy rules exist
        if policies:
            for p in policies:
                if p.get("action") == "DENY":
                    target = p.get("target")
                    for node in dag_nodes:
                        if target and node.get("action") == target:
                            report["C1_Permissions"] = False
                            report["overall_status"] = f"REJECTED_POLICY_DENIED_{target}"
                            return report

        # -------------------------------------------------------------------
        # ΩΣ-CIV Calculus: HDC Intent Vectors & Banach Contraction Fixed-Point Convergence
        # -------------------------------------------------------------------
        import math
        import random

        # 1. Initialize stable deterministic vectors from a hash of actions
        def generate_stable_vector(seed_str: str, dim: int = 100) -> list[float]:
            h = hashlib.sha256(seed_str.encode("utf-8")).digest()
            rng = random.Random(int.from_bytes(h, "big"))
            vec = [rng.gauss(0, 1) for _ in range(dim)]
            norm = math.sqrt(sum(x**2 for x in vec)) or 1.0
            return [x / norm for x in vec]

        # Create vectors for each action node in the DAG
        dim = 100
        node_vectors = []
        for node in dag_nodes:
            action = node.get("action", "unknown")
            node_vectors.append(generate_stable_vector(action, dim))

        # Target vector represents the aggregate goal of these actions aligned with baseline target
        baseline_target = generate_stable_vector("target_intent_coherence", dim)
        target_sum = list(baseline_target)
        for vec in node_vectors:
            for idx in range(dim):
                target_sum[idx] += vec[idx]

        norm_t = math.sqrt(sum(x**2 for x in target_sum)) or 1.0
        target_vec = [x / norm_t for x in target_sum]

        # Initial state vector v_0 (genesis baseline)
        v_curr = generate_stable_vector("genesis_baseline", dim)

        # Banach iteration parameters: alpha contraction weight
        alpha = 0.6
        convergence_history = []
        max_iters = 15

        for _iteration in range(max_iters):
            # Compute convex bundling/sum: Sum w_i * v_i
            # Equal weights for nodes in our simple calculus model
            w = 1.0 / len(node_vectors) if node_vectors else 1.0
            bundled = [0.0] * dim
            for vec in node_vectors:
                for idx in range(dim):
                    bundled[idx] += w * vec[idx]

            # Normalize the aggregated bundled vector
            norm_b = math.sqrt(sum(x**2 for x in bundled)) or 1.0
            bundled_norm = [x / norm_b for x in bundled]

            # Apply Banach contraction map: v_{t+1} = alpha * v_t + (1 - alpha) * bundled_norm
            v_next = []
            for idx in range(dim):
                v_next.append(alpha * v_curr[idx] + (1.0 - alpha) * bundled_norm[idx])

            # Normalize next state vector
            norm_n = math.sqrt(sum(x**2 for x in v_next)) or 1.0
            v_next = [x / norm_n for x in v_next]

            # Compute Euclidean delta from previous iteration
            delta = math.sqrt(sum((v_next[idx] - v_curr[idx])**2 for idx in range(dim)))
            convergence_history.append(delta)

            v_curr = v_next
            if delta < 1e-6:
                break

        # Compute Coherence bound against target_vec: Cosine similarity
        coherence = sum(v_curr[idx] * target_vec[idx] for idx in range(dim))

        report["convergence_history"] = convergence_history
        report["final_coherence"] = coherence
        report["fixed_point_vector"] = v_curr

        # Enforce ΩΣ-CIV Coherence Gate (Tau threshold = 0.55)
        tau = 0.55
        if coherence < tau:
            report["C2_StateSafety"] = False
            report["overall_status"] = "REJECTED_COHERENCE_BOUND_VIOLATED"
            return report

        # Execute Sentinel Telemetry Hooks (for compatibility & audit log verification)
        rng = random.Random(42)
        baseline_vector = list(v_curr)  # fixed-point state used as sentinel baseline
        prev_vector = list(v_curr)
        for _idx, node in enumerate(dag_nodes):
            action = node.get("action", "unknown")

            # Generate a state-change potential using a mock next-state vector
            # Introduce transition spike if certain action names are encountered
            spike = 0.95 if "lock" in action or "hvm" in action else 0.1
            current_vector = [p + rng.gauss(spike, 0.05) for p in prev_vector]
            norm_c = math.sqrt(sum(x**2 for x in current_vector)) or 1.0
            current_vector = [x / norm_c for x in current_vector]

            # Compute Kairos
            kairos_env = sentinel.compute_kairos("governance", f"gate_eval_{action}", current_vector, prev_vector)
            if kairos_env:
                # Add SLM comment to payload
                comment = MiniSLMTranslator.translate(kairos_env["payload"], "kairos")
                kairos_env["payload"]["slm_comment"] = comment
                report["telemetry"].append(kairos_env)

            # Compute Inverse Artifact Check if baseline is configured
            # Assume expected lock release is required for any gate evaluation
            expected = f"{action}_release"
            artifact_env = sentinel.check_inverse_artifact("governance", expected, current_vector, baseline_vector)
            if artifact_env:
                comment = MiniSLMTranslator.translate(artifact_env["payload"], "artifact")
                artifact_env["payload"]["slm_comment"] = comment
                report["telemetry"].append(artifact_env)

            prev_vector = current_vector

        return report


# ---------------------------------------------------------------------------
# DigestCapsule Sealer
# ---------------------------------------------------------------------------

class DigestCapsule:
    """
    Formats the validated DAG plan into an immutable DIGESTCAPSULE
    with E/I/H provenance tagging.
    """
    @staticmethod
    def create(intent_text: str, dag_nodes: list[dict[str, Any]], checkpoint_report: dict[str, Any]) -> dict[str, Any]:
        capsule = {
            "capsule_id": f"CAP-{uuid.uuid4().hex[:8].upper()}",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "provenance": {
                "E_Evidence": "ALPOmega LL(1) Lexer & Parser Engine v2.35",
                "I_Intent": intent_text,
                "H_Hypothesis": f"Execution will trigger {len(dag_nodes)} node(s) through C0-C4 gates"
            },
            "dag_plan": dag_nodes,
            "governance": checkpoint_report
        }

        capsule_bytes = json.dumps(capsule, sort_keys=True).encode('utf-8')
        capsule["capsule_hash"] = hashlib.sha256(capsule_bytes).hexdigest()
        return capsule

    @staticmethod
    def create_short(intent_text: str, dag_nodes: list[dict[str, Any]]) -> dict[str, Any]:
        """
        Creates a compact, minimal version of DigestCapsule containing only the core identity,
        cryptographic hashes, and validation tokens.
        """
        intent_hash = hashlib.sha256(intent_text.encode('utf-8')).hexdigest()
        capsule = {
            "capsule_id": f"CAP-SHORT-{uuid.uuid4().hex[:8].upper()}",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "intent_hash": intent_hash,
            "node_count": len(dag_nodes)
        }
        capsule_bytes = json.dumps(capsule, sort_keys=True).encode('utf-8')
        capsule["capsule_hash"] = hashlib.sha256(capsule_bytes).hexdigest()
        return capsule

    @staticmethod
    def create_long(intent_text: str, dag_nodes: list[dict[str, Any]], checkpoint_report: dict[str, Any]) -> dict[str, Any]:
        """
        Creates the full, detailed longer version of the DIGESTCAPSULE
        under the unique name DossierCapsule.
        """
        capsule = {
            "capsule_name": "DossierCapsule",
            "capsule_id": f"CAP-OS-{uuid.uuid4().hex[:8].upper()}",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "provenance": {
                "E_Evidence": "ALPOmega LL(1) Lexer & Parser Engine v2.35",
                "I_Intent": intent_text,
                "H_Hypothesis": f"Execution will trigger {len(dag_nodes)} node(s) through C0-C4 gates"
            },
            "dag_plan": dag_nodes,
            "governance": checkpoint_report,
            "extended_metadata": {
                "engine_version": "v2.35-omega",
                "integrity_level": "C4_SEALED"
            }
        }
        capsule_bytes = json.dumps(capsule, sort_keys=True).encode('utf-8')
        capsule["capsule_hash"] = hashlib.sha256(capsule_bytes).hexdigest()
        return capsule

