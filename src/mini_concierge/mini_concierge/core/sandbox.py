"""Sandbox module for safe execution of Python code and subprocesses."""
from __future__ import annotations

import ast
import re
import subprocess
from typing import Any


class StackOverflowMitigationException(Exception):
    """Raised when AST depth exceeds safe limits."""
    pass


class SecurityViolationException(Exception):
    """Raised when a security violation like a shell injection is detected."""
    pass


def check_ast_depth(code: str, max_depth: int = 10) -> None:
    """
    Parse Python code and check if the AST nesting depth exceeds max_depth.
    Also validates that forbidden imports/functions are not present (Item 6).
    """
    tree = ast.parse(code)
    forbidden_modules = {"os", "sys", "subprocess", "shutil", "socket", "requests", "urllib", "ctypes"}
    forbidden_functions = {"eval", "exec", "__import__", "getattr", "setattr", "open"}
    
    def _walk_and_check(node: ast.AST, current_depth: int) -> int:
        if current_depth > max_depth:
            raise StackOverflowMitigationException(
                f"AST depth limit breached. Max depth allowed is {max_depth}."
            )
        
        # Check Node Type Security Violations
        if isinstance(node, ast.Import):
            for name in node.names:
                if name.name.split('.')[0] in forbidden_modules:
                    raise SecurityViolationException(f"Forbidden module import: {name.name}")
        elif isinstance(node, ast.ImportFrom):
            if node.module and node.module.split('.')[0] in forbidden_modules:
                raise SecurityViolationException(f"Forbidden module import: {node.module}")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                if node.func.id in forbidden_functions:
                    raise SecurityViolationException(f"Forbidden function execution: {node.func.id}")
            elif isinstance(node.func, ast.Attribute):
                if node.func.attr in forbidden_functions:
                    raise SecurityViolationException(f"Forbidden attribute access: {node.func.attr}")
                    
        max_child_depth = current_depth
        for child in ast.iter_child_nodes(node):
            child_depth = _walk_and_check(child, current_depth + 1)
            if child_depth > max_child_depth:
                max_child_depth = child_depth
        return max_child_depth

    _walk_and_check(tree, 0)


def lexical_scan(code: str) -> None:
    """
    Perform a basic lexical scan to reject obviously malicious or disallowed constructs (Item 6).
    """
    forbidden_patterns = [
        r"__subclasses__",
        r"__globals__",
        r"__builtins__",
        r"__class__"
    ]
    for pattern in forbidden_patterns:
        if re.search(pattern, code):
            raise SecurityViolationException(f"Lexical scan rejected disallowed pattern: {pattern}")



class SecureSubprocess:
    """Wraps subprocess execution to prevent shell injection."""
    
    UNSAFE_CHARS = re.compile(r"[;&\|`\$\(\)]")

    @classmethod
    def run(cls, cmd: str | list[str], **kwargs: Any) -> subprocess.CompletedProcess:
        """
        Run a subprocess command safely.
        
        Args:
            cmd: Command to run. If string, it will be checked for unsafe shell characters.
                 If list, each argument will be checked.
            kwargs: Passed to subprocess.run.
            
        Raises:
            SecurityViolationException: If illegal shell characters are found.
        """
        if isinstance(cmd, str):
            if cls.UNSAFE_CHARS.search(cmd):
                raise SecurityViolationException(f"Illegal subprocess arguments in command: {cmd}")
        else:
            for arg in cmd:
                if cls.UNSAFE_CHARS.search(arg):
                    raise SecurityViolationException(f"Illegal subprocess arguments in arg: {arg}")
        
        # Enforce no shell=True for security
        if kwargs.get("shell", False):
            raise SecurityViolationException("shell=True is strictly prohibited in SecureSubprocess.")

        return subprocess.run(cmd, **kwargs)
