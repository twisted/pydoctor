
"""
This is a module demonstrating PEP 695.
"""

from typing import Callable, Sized

type Scalar = int | float | str
type Pair[T] = tuple[T, T]
type Tree[T] = T | list[Tree[T]]  # Recursive alias.


def identity[T](value: T) -> T:
    return value

def size[T: Sized](value: T) -> int:  # Upper bound.
    return len(value)


def concatenate[T: (str, bytes)](a: T, b: T) -> T:  # Constraints.
    return a + b


def make_tuple[*Ts](*values: *Ts) -> tuple[*Ts]:  # TypeVarTuple.
    return values


def traced[**P, R](func: Callable[P, R]) -> Callable[P, R]:
    # ParamSpec preserves the callable's parameter signature.
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        print(f"Calling {func.__name__}")
        return func(*args, **kwargs)

    return wrapper


# ---------------------------------------------------------------------------
# Generic classes
# ---------------------------------------------------------------------------

class Box[T]:
    def __init__(self, value: T) -> None:
        self._value = value

    def get(self) -> T:
        return self._value

    def map[U](self, func: Callable[[T], U]) -> "Box[U]":
        # U is a method-specific type parameter.
        # Box is quoted to avoid evaluating it before class definition ends.
        return Box(func(self._value))


class Catalogue[T]:
    # Class-scoped alias capturing the enclosing T.
    type Items = list[T]

    def __init__(self, items: Items) -> None:
        self._items = items

    def items(self) -> Items:
        return self._items


class Derived[T](Box[T]):
    """Generic inheritance."""

    def duplicate(self) -> tuple[T, T]:
        return self._value, self._value
