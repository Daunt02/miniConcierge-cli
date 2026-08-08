import pytest
from mini_concierge.cli.core.hvm_engine import (
    AbstractExecutionMachine,
    EVar,
    EVal,
    ELet,
    EIntr,
    EMeas,
    EPar,
    EHalt,
    blake3_hash
)

def test_aem_var_reduction():
    # x -> 42
    aem = AbstractExecutionMachine(EVar("x"), env={"x": 42})
    res = aem.run()
    assert isinstance(res, EVal)
    assert res.value == 42

def test_aem_let_reduction():
    # let x = 5 in x + 10
    expr = ELet("x", EVal(5), EIntr("add", [EVar("x"), EVal(10)]))
    aem = AbstractExecutionMachine(expr)
    res = aem.run()
    assert isinstance(res, EVal)
    assert res.value == 15

def test_aem_meas_entropy_reduction():
    # meas(10) -> deterministic valuation using history tape seed
    expr = EMeas(EVal(10))
    aem = AbstractExecutionMachine(expr)
    seed = aem.get_seed()
    expected_val = (seed % 100) + 10
    
    res = aem.run()
    assert isinstance(res, EVal)
    assert res.value == expected_val

def test_aem_par_deterministic_ordering():
    # par([x + 1, y + 2])
    # x = 10, y = 20
    # Before reduction, sub-expressions should be sorted by BLAKE3(expr) representation
    # to guarantee deterministic parallel step reduction ordering.
    sub1 = EIntr("add", [EVar("x"), EVal(1)]) # "Intr(add, [Var(x), Val(1)])"
    sub2 = EIntr("add", [EVar("y"), EVal(2)]) # "Intr(add, [Var(y), Val(2)])"
    
    h1 = blake3_hash(str(sub1).encode("utf-8"))
    h2 = blake3_hash(str(sub2).encode("utf-8"))
    
    expr = EPar([sub1, sub2])
    aem = AbstractExecutionMachine(expr, env={"x": 10, "y": 20})
    
    # Take one step, it should reduce whichever has the smaller hash first
    aem.step()
    
    # Retrieve reduced sub-expressions
    current_par = aem.expr
    assert isinstance(current_par, EPar)
    
    if h1 < h2:
        # sub1 reduced first: x + 1 -> 11 (partially reduced to Intr(add, [Val(10), Val(1)]))
        assert isinstance(current_par.exprs[0].args[0], EVal)
        assert current_par.exprs[0].args[0].value == 10
        assert not isinstance(current_par.exprs[1].args[0], EVal)
    else:
        # sub2 reduced first: y + 2 -> 22 (partially reduced to Intr(add, [Val(20), Val(2)]))
        assert isinstance(current_par.exprs[1].args[0], EVal)
        assert current_par.exprs[1].args[0].value == 20
        assert not isinstance(current_par.exprs[0].args[0], EVal)
        
    # Reduce completely
    final = aem.run()
    assert isinstance(final, EVal)
    assert final.value == [11, 22]
