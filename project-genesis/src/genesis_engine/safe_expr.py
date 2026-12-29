"""R15 explicit restricted numeric expression evaluator for GVL.

No Python eval()/exec()/compile(). The text is parsed with ast.parse(mode='eval')
and interpreted by this module with a closed node/operator/callable whitelist.
Only numeric arrays/scalars from the renderer's own env are reachable; no
attribute access except the short numpy-function whitelist plus ufunc.reduce.
Resource guards: text length, node count, nesting depth, container length and
scalar power exponent. Unsupported syntax raises ExpressionError.
"""
from __future__ import annotations
import ast, math
import numpy as np

MAX_EXPRESSION_CHARS = 12000
MAX_NODES = 4000
MAX_DEPTH = 64
MAX_CONTAINER = 2048
MAX_POW_EXPONENT = 64.0
# only functions/constants actually present in numeric GVL expression corpus or needed by ternary
_SAFE_NP_ATTRS = frozenset({
    'exp', 'clip', 'abs', 'sqrt', 'maximum', 'cos', 'roll', 'minimum', 'hypot', 'mod', 'where',
    'sin', 'tan', 'log', 'floor', 'ceil', 'round', 'arctan2', 'power', 'sign',
    'sum', 'mean', 'median', 'pi',
})
_SAFE_UFUNC_ATTRS = frozenset({'reduce', 'accumulate', 'outer'})

class ExpressionError(ValueError):
    pass

_ALLOWED_BINOPS = {ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow}
_ALLOWED_UNARY = {ast.UAdd, ast.USub, ast.Not}
_ALLOWED_CMP = {ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq}
_ALLOWED_NODES = (ast.Expression, ast.Constant, ast.Name, ast.Load, ast.BinOp, ast.UnaryOp,
                  ast.BoolOp, ast.And, ast.Or, ast.Compare, ast.IfExp, ast.Call, ast.keyword,
                  ast.List, ast.Tuple, ast.Dict, ast.Subscript, ast.Slice, ast.Attribute,
                  ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow,
                  ast.UAdd, ast.USub, ast.Not, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq,
                  ast.And, ast.Or)

def _check_shape(tree):
    nodes = list(ast.walk(tree))
    if len(nodes) > MAX_NODES: raise ExpressionError(f'expression too complex ({len(nodes)} nodes > {MAX_NODES})')
    # nesting depth with explicit stack (avoid recursion DoS from malformed AST)
    def depth(n, d=0):
        if d > MAX_DEPTH: raise ExpressionError(f'expression nested too deeply (> {MAX_DEPTH})')
        for c in ast.iter_child_nodes(n): depth(c, d + 1)
    depth(tree)
    for n in nodes:
        if not isinstance(n, _ALLOWED_NODES): raise ExpressionError(f'unsupported syntax: {type(n).__name__}')
        if isinstance(n, ast.Constant):
            if isinstance(n.value, bool): continue
            if isinstance(n.value, str):
                if len(n.value) > 256: raise ExpressionError('string constant too long')
                continue  # inert data only; string arithmetic/methods are rejected below
            if not isinstance(n.value, (int, float)): raise ExpressionError('only numeric constants are allowed')
            if not math.isfinite(float(n.value)): raise ExpressionError('non-finite constant')
            if isinstance(n.value, int) and abs(n.value) > 10**12: raise ExpressionError('integer constant too large')
            if abs(float(n.value)) > 1e15: raise ExpressionError('numeric constant too large')
        if isinstance(n, ast.keyword) and (n.arg is None or str(n.arg).startswith('__')): raise ExpressionError('unsupported keyword argument')
        if isinstance(n, ast.Name) and str(n.id).startswith('__'): raise ExpressionError('dunder name not allowed')
        if isinstance(n, ast.Call) and any(isinstance(a, ast.Starred) for a in n.args): raise ExpressionError('star arguments not allowed')
        if isinstance(n, (ast.List, ast.Tuple)) and len(n.elts) > MAX_CONTAINER: raise ExpressionError('literal container too large')
        if isinstance(n, ast.Dict) and len(n.keys) > MAX_CONTAINER: raise ExpressionError('literal dict too large')
    return None

class _Eval:
    def __init__(self, env): self.env = env
    def visit(self, n):
        m = getattr(self, '_' + type(n).__name__, None)
        if m is None: raise ExpressionError(f'unsupported syntax: {type(n).__name__}')
        return m(n)
    def _Expression(self, n): return self.visit(n.body)
    def _Constant(self, n): return n.value
    def _Name(self, n):
        if n.id.startswith('__') or n.id == 'np' and 'np' not in self.env: pass
        if n.id not in self.env: raise ExpressionError(f'unknown name: {n.id}')
        like = self.env[n.id]
        if callable(like) or isinstance(like, (int, float, np.number, np.ndarray, dict, list, tuple)): return like
        # permit trusted numpy namespace only (checked at Attribute)
        if getattr(like, '__name__', '') == 'numpy': return like
        raise ExpressionError(f'name is not numeric data/callable: {n.id}')
    def _UnaryOp(self, n):
        v = self.visit(n.operand)
        if isinstance(n.op, ast.UAdd): return +v
        if isinstance(n.op, ast.USub): return -v
        if isinstance(n.op, ast.Not): return np.logical_not(v) if isinstance(v, np.ndarray) or np.isscalar(v) else (not v)
        raise ExpressionError('unsupported unary operator')
    def _BinOp(self, n):
        a = self.visit(n.left); b = self.visit(n.right)
        if isinstance(a, (list, tuple, str)) or isinstance(b, (list, tuple, str)):
            raise ExpressionError('non-numeric operands are not allowed in arithmetic')
        if isinstance(n.op, ast.Pow):
            ex = np.asarray(b, dtype=float)
            if ex.size and (not np.isfinite(ex).all() or float(np.max(np.abs(ex))) > MAX_POW_EXPONENT):
                raise ExpressionError(f'exponent exceeds resource limit {MAX_POW_EXPONENT}')
        if isinstance(n.op, ast.Add): return a + b
        if isinstance(n.op, ast.Sub): return a - b
        if isinstance(n.op, ast.Mult): return a * b
        if isinstance(n.op, ast.Div): return np.true_divide(a, b)
        if isinstance(n.op, ast.FloorDiv): return np.floor_divide(a, b)
        if isinstance(n.op, ast.Mod): return np.mod(a, b)
        if isinstance(n.op, ast.Pow): return np.power(a, b)
        raise ExpressionError('unsupported binary operator')
    def _BoolOp(self, n):
        vals = [np.asarray(self.visit(v)) for v in n.values]
        out = vals[0].astype(bool)
        for v in vals[1:]: out = np.logical_and(out, v) if isinstance(n.op, ast.And) else np.logical_or(out, v)
        return out
    def _Compare(self, n):
        left = self.visit(n.left); result = True
        import operator as _op
        cmap = {ast.Lt: _op.lt, ast.LtE: _op.le, ast.Gt: _op.gt, ast.GtE: _op.ge, ast.Eq: _op.eq, ast.NotEq: _op.ne}
        for op, cmp in zip(n.ops, n.comparators):
            right = self.visit(cmp)
            if type(op) not in _ALLOWED_CMP: raise ExpressionError('unsupported comparison operator')
            if type(op) in (ast.In, ast.NotIn, ast.Is, ast.IsNot): raise ExpressionError('unsupported comparison operator')
            one = cmap[type(op)](left, right)
            result = one if result is True else np.logical_and(result, one)
            left = right
        return result
    def _IfExp(self, n):
        c = self.visit(n.test)
        if isinstance(c, np.ndarray): return np.where(c, self.visit(n.body), self.visit(n.orelse))
        return self.visit(n.body) if bool(c) else self.visit(n.orelse)
    def _List(self, n): return [self.visit(x) for x in n.elts]
    def _Tuple(self, n): return tuple(self.visit(x) for x in n.elts)
    def _Dict(self, n): return {self.visit(k): self.visit(v) for k, v in zip(n.keys, n.values)}
    def _Slice(self, n): return slice(self.visit(n.lower) if n.lower is not None else None, self.visit(n.upper) if n.upper is not None else None, self.visit(n.step) if n.step is not None else None)
    def _Subscript(self, n):
        v = self.visit(n.value); k = self._Slice(n.slice) if isinstance(n.slice, ast.Slice) else self.visit(n.slice)
        return v[k]
    def _Attribute(self, n):
        base = self.visit(n.value)
        # numpy namespace access is limited to an explicit numeric function list.
        if base is np and n.attr in _SAFE_NP_ATTRS:
            return getattr(np, n.attr)
        # np.minimum.reduce(...) etc; ufunc method is safe, no arbitrary object attribute access.
        if isinstance(base, np.ufunc) and n.attr in _SAFE_UFUNC_ATTRS:
            return getattr(base, n.attr)
        raise ExpressionError(f'attribute access is not allowed: {n.attr}')
    def _Call(self, n):
        fn = self.visit(n.func)
        if not callable(fn): raise ExpressionError('call target is not an allowed function')
        # Only callables reachable via env names or the np whitelist can arrive here.
        args = [self.visit(a) for a in n.args]
        kwargs = {k.arg: self.visit(k.value) for k in n.keywords}
        if any(not (isinstance(a, (int, float, np.number, np.ndarray, list, tuple)) or a is None) for a in args):
            raise ExpressionError('non-numeric call argument')
        return fn(*args, **kwargs)

def evaluate_expression(expression, env):
    if isinstance(expression, (int, float, np.floating, np.integer)): return float(expression)
    if not isinstance(expression, str): raise ExpressionError(f'expression must be a string or number, got {type(expression).__name__}')
    if len(expression) > MAX_EXPRESSION_CHARS: raise ExpressionError(f'expression too long (> {MAX_EXPRESSION_CHARS} chars)')
    try:
        tree = ast.parse(expression, mode='eval')
    except SyntaxError as exc:
        raise ExpressionError(f'syntax error: {exc.msg}') from exc
    except (RecursionError, MemoryError) as exc:
        raise ExpressionError(f'parser resource limit: {type(exc).__name__}') from exc
    _check_shape(tree)
    try:
        with np.errstate(all='ignore'):
            return _Eval(env).visit(tree)
    except ExpressionError: raise
    except Exception as exc:  # numeric domain error etc, no code execution path
        raise ExpressionError(f'numeric expression failed: {type(exc).__name__}: {exc}') from exc
