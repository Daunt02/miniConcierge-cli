"""
Deterministic language-agnostic Xorshift128+ PRNG implementation.
Provides bit-identical random sequences across Python, C#, Rust, C++, and Go runtimes.
Solves Technical Debt TD-1 (Cross-Language PRNG Determinism).
"""

MASK64 = 0xFFFFFFFFFFFFFFFF

class Xorshift128Plus:
    """
    Deterministic 64-bit Xorshift128+ pseudo-random number generator.
    Guarantees cross-platform bit-identical outputs.
    """
    def __init__(self, seed: int):
        seed64 = seed & MASK64
        if seed64 == 0:
            seed64 = 0x8A5CD789635D2DFF
            
        self.s0 = seed64
        self.s1 = (seed64 ^ 0x4CF5AD432745937F) & MASK64
        if self.s1 == 0:
            self.s1 = 0x123456789ABCDEF0

    def next_uint64(self) -> int:
        """Generates the next unsigned 64-bit integer."""
        x = self.s0
        y = self.s1
        self.s0 = y
        
        x = (x ^ ((x << 23) & MASK64)) & MASK64
        self.s1 = (x ^ y ^ (x >> 17) ^ (y >> 26)) & MASK64
        return (self.s1 + y) & MASK64

    def choice_bipolar(self) -> int:
        """Returns -1 or 1 deterministically based on the lowest bit."""
        val = self.next_uint64()
        return 1 if (val & 1) else -1


def get_deterministic_bipolar_vector(token: str, d: int = 1024, use_xorshift: bool = True) -> list[int]:
    """
    Generates a cross-platform deterministic bipolar base hypervector for a given token string.
    Uses Xorshift128+ PRNG seeded via SHA-256.
    """
    import hashlib
    sha = hashlib.sha256(token.encode('utf-8')).digest()
    seed_val = int.from_bytes(sha[:8], byteorder='big')
    
    prng = Xorshift128Plus(seed_val)
    return [prng.choice_bipolar() for _ in range(d)]
