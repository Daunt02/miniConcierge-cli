# ALPω Layer 0: Intent Calculus (IC_Ω) Formal Specification

## 1. Category-Theoretic Bedrock
The Intent Calculus ($IC_\Omega$) models computation as a Symmetric Monoidal Effect Category $(\mathcal{I}\text{ntent}, \otimes, I, \mathcal{M})$:
- **Objects ($\mathcal{O}$):** Valid computational state types $A, B, C \in \mathcal{T}$.
- **Morphisms ($\mathcal{M}$):** State transformation arrows $f: A \to T_E B$, where $T_E$ parameterizes accumulated effects $E$.
- **Tensor Product ($\otimes$):** Order-invariant parallel composition ($A \otimes B \cong B \otimes A$).

## 2. Kleisli Composition & Monoidal Laws
$$\text{Kleisli Composition: } (g \circ_{\mathcal{M}} f)(x) = \text{bind}(f(x), \lambda y. g(y))$$
$$\text{Effect Monoid: } E = E_1 \cup E_2$$

- **Associativity:** $(A \otimes B) \otimes C \cong A \otimes (B \otimes C)$
- **Unit Laws:** $A \otimes I \cong A \cong I \otimes A$
- **Symmetry:** $A \otimes B \cong B \otimes A$

## 3. Typing Judgments & Inference Rules
$$\text{General Form: } \Gamma; C \vdash e : \tau ! E$$

- **[T-VAR]:** $\frac{x:\tau \in \Gamma}{\Gamma; C \vdash x : \tau ! \emptyset}$
- **[T-LIT]:** $\frac{v \in \text{BaseType}(B)}{\Gamma; C \vdash v : \text{Deterministic}\langle B \rangle ! \text{Pure}}$
- **[T-INTRINSIC]:** $\frac{\Gamma; C \vdash e : \tau ! E \quad \text{Cap}(f) \in C}{\Gamma; C \vdash \odot f(e) : \text{Stochastic}\langle \tau' \rangle ! (E \cup \{\text{Stochastic}\})}$
- **[T-COLLAPSE]:** $\frac{\Gamma; C \vdash e : \text{Stochastic}\langle \tau \rangle ! E_1 \quad \Gamma; C \vdash m : \text{Metric}\langle \tau \rangle ! \text{Pure}}{\Gamma; C \vdash \nabla m(e) \ge v : \text{Deterministic}\langle \tau \rangle ! (E_1 \setminus \{\text{Stochastic}\})}$

## 4. Hardware Memory & Determinism Axioms
1. **IEEE 754 FTZ:** Strict Mode `roundTiesToEven`. Subnormals flushed to zero. Division 0/0 panics deterministically (`E-MATH-OVERFLOW`).
2. **BLAKE3 CBE:** Canonical Binary Encoding before hashing.
3. **Lexicographical Topological Sort:** Execution order of independent parallel nodes $e_1 \otimes e_2$ is scheduled strictly by $H(e_1) < H(e_2)$.
4. **Cryptographic Entropy Tape:** Pseudo-random seeds derived strictly from $S_n = \text{BLAKE3}(H_{n-1})$.
