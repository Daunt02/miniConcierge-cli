"""
ALPOmega Full Language Lexer, Parser, AST Evaluator, Governance Gates, and DigestCapsule Sealer.

Covers all 8 Lexical Families (S, O, D, P, F, M, R, L), Hyper-Dimensional Computing (HDC) binding/bundling,
C0-C4 policy enforcement, and DAG transformation.
"""
from __future__ import annotations

import re
import json
import uuid
import math
import hashlib
from enum import Enum, auto
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple, Union, Set

# Attempt to import miniHDC Hypervector engine, fallback to lightweight inline vector math if unavailable
try:
    from miniHDC.engine import Hypervector  # type: ignore
except ImportError:
    class Hypervector:
        def __init__(self, data: List[float]):
            norm = math.sqrt(sum(x * x for x in data)) or 1.0
            self.data = [x / norm for x in data]
            self.dimension = len(data)

        @classmethod
        def random(cls, dimension: int = 1024, seed: Optional[int] = None) -> Hypervector:
            import random
            rng = random.Random(seed)
            data = [rng.gauss(0, 1) for _ in range(dimension)]
            return cls(data)

        def bind(self, other: Hypervector) -> Hypervector:
            dim = max(self.dimension, other.dimension)
            d1 = self.data + [0.0] * (dim - len(self.data))
            d2 = other.data + [0.0] * (dim - len(other.data))
            bound = [a * b for a, b in zip(d1, d2)]
            return Hypervector(bound)

        @classmethod
        def bundle(cls, vectors: List[Hypervector]) -> Hypervector:
            if not vectors:
                return cls([0.0] * 1024)
            dim = max(v.dimension for v in vectors)
            summed = [0.0] * dim
            for v in vectors:
                for i, val in enumerate(v.data):
                    summed[i] += val
            return cls(summed)

        def similarity(self, other: Hypervector) -> float:
            dim = min(self.dimension, other.dimension)
            dot = sum(self.data[i] * other.data[i] for i in range(dim))
            return float(dot)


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
        self.tokens: List[Token] = []

    def tokenize(self) -> List[Token]:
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

    def _advance(self, count: int = 1):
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
    def __init__(self, statements: List[ASTNode]):
        self.statements = statements


class PolicyStackNode(ASTNode):
    def __init__(self, rules: List[ASTNode]):
        self.rules = rules


class PolicyRuleNode(ASTNode):
    def __init__(self, action: str, target: Optional[str] = None, params: Optional[Dict[str, Any]] = None):
        self.action = action  # ALLOW, DENY, denybydefault, etc.
        self.target = target
        self.params = params or {}


class IntentVerbNode(ASTNode):
    def __init__(self, verb: str, args: List[Any], kwargs: Dict[str, Any]):
        self.verb = verb  # pack_publish, hvm_execute, etc.
        self.args = args
        self.kwargs = kwargs


class GradientMetricNode(ASTNode):
    def __init__(self, metric_name: str, op: str, threshold: float):
        self.metric_name = metric_name  # stability, fairness, drift, etc.
        self.op = op                    # <, >, <=, >=, ==
        self.threshold = threshold


class HDCOperationNode(ASTNode):
    def __init__(self, op_type: str, operands: List[ASTNode]):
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
    def __init__(self, resource_type: str, name: str, params: Dict[str, Any]):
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
    def __init__(self, tokens: List[Token]):
        self.tokens = tokens
        self.pos = 0

    def parse(self) -> ProgramNode:
        statements = []
        while not self._is_at_end():
            stmt = self._parse_statement()
            if stmt:
                statements.append(stmt)
        return ProgramNode(statements)

    def _parse_statement(self) -> Optional[ASTNode]:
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
        params = {}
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

    def _advance(self, count: int = 1):
        self.pos += count

    def _is_at_end(self) -> bool:
        return self.pos >= len(self.tokens) or self.tokens[self.pos].family == LexicalFamily.EOF

    def _expect(self, type_name: str):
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
    def __init__(self):
        self.vocabulary_map = {
            r"(?i)(seal|pack|publish|capsule)": {"action": "pack_publish", "deps": []},
            r"(?i)(hash|geometry poetry)": {"action": "pack_hash", "deps": []},
            r"(?i)(run|execute|hvm|sandbox)": {"action": "hvm_execute", "deps": []},
            r"(?i)(verify|check|ledger)": {"action": "ledger_verify", "deps": []},
            r"(?i)(auction|bid|quorum)": {"action": "auction", "deps": []},
            r"(?i)(slash|penalty)": {"action": "slash", "deps": []},
            r"(?i)(scrub|sanitize|clean)": {"action": "scrub_sensitive_keys", "deps": []}
        }

    def parse_intent(self, text: str) -> List[Dict[str, Any]]:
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
    def __init__(self):
        self.env: Dict[str, Any] = {
            "SEED": 42,
            "VEC_DIM": 1024,
            "∇ stability": 0.01,
            "∇ fairness": 0.98,
            "∇ drift": 0.02,
            "∇ coherence": 0.99,
            "∇ entropy": 0.05,
            "∇ latency": 12.5
        }
        self.executed_nodes: List[Dict[str, Any]] = []
        self.policies: List[Dict[str, Any]] = []

    def evaluate(self, code: str) -> Dict[str, Any]:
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
    Legacy ALPOmega checkpoint gates over proposed DAG plans and scripts.

    C0_Syntax: genuinely evaluated (non-empty, no NO_OP actions).
    C1_Permissions: genuinely evaluated (DENY policy targets).
    C2_StateSafety / C3_LedgerReady / C4_SealApproval: NOT EVALUATED by this
    legacy path -- no recoverable evaluation contract exists on raw ALPOmega
    dict-nodes. They are reported as "NOT_EVALUATED", never as passed, and
    overall_status can never be "APPROVED" (fail-closed: "GATES_INCOMPLETE").
    For full C0-C4 evaluation use gate_engine.run_gate_sequence with an
    ExecutionDag.
    """
    @staticmethod
    def run_gates(dag_nodes: List[Dict[str, Any]], policies: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        """Evaluate the legacy ALPOmega checkpoint gates.

        Truthfulness contract (MUSE-COMPLETION-001):
        - C0 (syntax) and C1 (permission/DENY policy) are genuinely evaluated.
        - C2 (state safety), C3 (ledger readiness) and C4 (seal approval)
          have NO recoverable evaluation contract on raw ALPOmega dict-nodes,
          so they are reported as ``"NOT_EVALUATED"`` -- never as passed.
        - ``overall_status`` is ``"APPROVED"`` only when every required gate
          was evaluated and passed. With C2-C4 unevaluated the status is
          ``"GATES_INCOMPLETE"``: fail-closed, never an approval.
        - The deterministic intent-coherence computation is retained as a
          labeled heuristic (``intent_coherence_heuristic``). It is a
          hash-derived vector similarity, NOT a state-safety proof, and it
          does not drive any gate verdict.
        - No synthetic sentinel telemetry is generated: telemetry recorded
          here would be fabricated evidence, not observation.
        """
        import hashlib
        import math
        import random

        UNEVALUATED = "NOT_EVALUATED"
        report: Dict[str, Any] = {
            "C0_Syntax": True,
            "C1_Permissions": True,
            "C2_StateSafety": UNEVALUATED,
            "C3_LedgerReady": UNEVALUATED,
            "C4_SealApproval": UNEVALUATED,
            "gate_coverage": "PARTIAL (C0, C1 evaluated; C2-C4 not evaluated by this legacy path)",
            "overall_status": "GATES_INCOMPLETE",
            "telemetry": [],
            "convergence_history": [],
            "intent_coherence_heuristic": None,
            "note": (
                "C2/C3/C4 have no recoverable evaluation contract on raw "
                "ALPOmega dict-nodes. Use gate_engine.run_gate_sequence with "
                "an ExecutionDag for full C0-C4 evaluation."
            ),
        }

        # C0: syntax -- genuinely evaluated.
        if not dag_nodes:
            report["C0_Syntax"] = False
            report["overall_status"] = "REJECTED_EMPTY_DAG"
            return report
        for node in dag_nodes:
            if node.get("action") == "NO_OP":
                report["C0_Syntax"] = False
                report["overall_status"] = "REJECTED_SYNTAX_ERROR"
                return report

        # C1: permissions -- genuinely evaluated against DENY policies.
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
        # Deterministic intent-coherence heuristic (NOT a safety gate).
        # Hash-derived vector similarity over action names. Retained because
        # it is deterministic and covered by tests, but it proves nothing
        # about state safety and drives no verdict.
        # -------------------------------------------------------------------
        def generate_stable_vector(seed_str: str, dim: int = 100) -> List[float]:
            h = hashlib.sha256(seed_str.encode("utf-8")).digest()
            rng = random.Random(int.from_bytes(h, "big"))
            vec = [rng.gauss(0, 1) for _ in range(dim)]
            norm = math.sqrt(sum(x**2 for x in vec)) or 1.0
            return [x / norm for x in vec]

        dim = 100
        node_vectors = [generate_stable_vector(node.get("action", "unknown"), dim)
                        for node in dag_nodes]

        baseline_target = generate_stable_vector("target_intent_coherence", dim)
        target_sum = list(baseline_target)
        for vec in node_vectors:
            for idx in range(dim):
                target_sum[idx] += vec[idx]
        norm_t = math.sqrt(sum(x**2 for x in target_sum)) or 1.0
        target_vec = [x / norm_t for x in target_sum]

        v_curr = generate_stable_vector("genesis_baseline", dim)
        alpha = 0.6
        convergence_history = []
        for _iteration in range(15):
            w = 1.0 / len(node_vectors) if node_vectors else 1.0
            bundled = [0.0] * dim
            for vec in node_vectors:
                for idx in range(dim):
                    bundled[idx] += w * vec[idx]
            norm_b = math.sqrt(sum(x**2 for x in bundled)) or 1.0
            bundled_norm = [x / norm_b for x in bundled]
            v_next = [alpha * v_curr[idx] + (1.0 - alpha) * bundled_norm[idx]
                      for idx in range(dim)]
            norm_n = math.sqrt(sum(x**2 for x in v_next)) or 1.0
            v_next = [x / norm_n for x in v_next]
            delta = math.sqrt(sum((v_next[idx] - v_curr[idx])**2 for idx in range(dim)))
            convergence_history.append(delta)
            v_curr = v_next
            if delta < 1e-6:
                break

        coherence = sum(v_curr[idx] * target_vec[idx] for idx in range(dim))
        report["convergence_history"] = convergence_history
        report["intent_coherence_heuristic"] = coherence
        # Kept for backward-compatible display consumers; explicitly NOT a gate.
        report["final_coherence"] = coherence

        return report


# ---------------------------------------------------------------------------
# DigestCapsule Sealer
# ---------------------------------------------------------------------------

class DigestCapsule:
    """
    Formats the validated DAG plan into an immutable DIGESTCAPSULE
    with E/I/H provenance tagging.

    NOTE: this is the legacy ALPOmega capsule builder. A separate,
    always-signed ``DigestCapsule`` lives in
    ``mini_concierge.cli.core.digestcapsule``; the two share a name but
    have different semantics. This builder only claims ``C4_SEALED``
    when it actually Ed25519-signs the capsule (see ``create_long``).
    """
    @staticmethod
    def create(intent_text: str, dag_nodes: List[Dict[str, Any]], checkpoint_report: Dict[str, Any]) -> Dict[str, Any]:
        capsule = {
            "capsule_id": f"CAP-{uuid.uuid4().hex[:8].upper()}",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "provenance": {
                "E_Evidence": "ALPOmega LL(1) Lexer & Parser Engine v2.35",
                "I_Intent": intent_text,
                "H_Hypothesis": f"Execution will trigger {len(dag_nodes)} node(s); legacy C0-C1 gates evaluated, C2-C4 not evaluated by this path"
            },
            "dag_plan": dag_nodes,
            "governance": checkpoint_report
        }

        capsule_bytes = json.dumps(capsule, sort_keys=True).encode('utf-8')
        capsule["capsule_hash"] = hashlib.sha256(capsule_bytes).hexdigest()
        return capsule

    @staticmethod
    def create_short(intent_text: str, dag_nodes: List[Dict[str, Any]]) -> Dict[str, Any]:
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
    def create_long(intent_text: str, dag_nodes: List[Dict[str, Any]], checkpoint_report: Dict[str, Any], key_path: Optional[str] = None) -> Dict[str, Any]:
        """
        Creates the full, detailed longer version of the DIGESTCAPSULE
        under the unique name DossierCapsule.

        The ``C4_SEALED`` integrity claim is made ONLY when the capsule is
        actually Ed25519-signed. With no signing key available the capsule
        is honestly labeled ``UNSEALED`` -- a seal claim on an unsigned
        dict would be fabricated.
        """
        from mini_concierge.cli.core.crypto import sign_payload

        capsule = {
            "capsule_name": "DossierCapsule",
            "capsule_id": f"CAP-OS-{uuid.uuid4().hex[:8].upper()}",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "provenance": {
                "E_Evidence": "ALPOmega LL(1) Lexer & Parser Engine v2.35",
                "I_Intent": intent_text,
                "H_Hypothesis": f"Execution will trigger {len(dag_nodes)} node(s); legacy C0-C1 gates evaluated, C2-C4 not evaluated by this path"
            },
            "dag_plan": dag_nodes,
            "governance": checkpoint_report,
            "extended_metadata": {
                "engine_version": "v2.35-omega",
            }
        }
        capsule_bytes = json.dumps(capsule, sort_keys=True).encode('utf-8')
        capsule["capsule_hash"] = hashlib.sha256(capsule_bytes).hexdigest()

        # C4_SEALED requires a real signature. The seal claim is set BEFORE
        # signing so the signature binds the claim itself; without a
        # registered key there is no seal to claim and the capsule is
        # honestly labeled UNSEALED.
        capsule["extended_metadata"]["integrity_level"] = "C4_SEALED"
        capsule["extended_metadata"]["signature_algorithm"] = "ed25519-v1"
        try:
            to_sign = json.dumps(capsule, sort_keys=True, separators=(',', ':')).encode('utf-8')
            capsule["signature"] = sign_payload(to_sign, key_path=key_path)
        except FileNotFoundError:
            capsule["extended_metadata"]["integrity_level"] = "UNSEALED"
            capsule["extended_metadata"].pop("signature_algorithm", None)

        return capsule

    @staticmethod
    def verify_long(capsule: Dict[str, Any], public_key_path: Optional[str] = None) -> bool:
        """
        Verifies the Ed25519 signature of a ``create_long`` DossierCapsule.
        Returns False when the capsule carries no signature (UNSEALED) or
        when the signature does not verify -- never raises for a bad signature.
        """
        from mini_concierge.cli.core.crypto import verify_payload

        sig = capsule.get("signature")
        if not sig:
            return False
        payload_to_verify = capsule.copy()
        payload_to_verify.pop("signature", None)
        serialized = json.dumps(payload_to_verify, sort_keys=True, separators=(',', ':')).encode('utf-8')
        try:
            return bool(verify_payload(serialized, sig, public_key_path=public_key_path))
        except FileNotFoundError:
            # No verification key registered: cannot confirm the seal.
            return False

