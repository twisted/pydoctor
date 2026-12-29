
import typing as t
type One = t.Literal['1', 1]
type IntFunc[**P] = t.Callable[P, int]  # ParamSpec
type LabeledTuple[*Ts] = tuple[str, *Ts]  # TypeVarTuple
type HashableSequence[T: t.Hashable] = t.Sequence[T]  # TypeVar with bound
type IntOrStrSequence[T: (int, str)] = t.Sequence[T]  # TypeVar with constraints

from typing import Final
T = 0 # T refers to the global variable

class Outer[T, V]:
    T = 1

    # T refers to the local variable scoped to class 'Outer'
    T_1: Final = bool[T]

    class Inner:
        T = 2

        # T refers to the local variable within 'Inner'
        T_2: Final = bool[T]

        def inner_method(self):
            # T refers to the type parameter scoped to class 'Outer';
            # If 'Outer' did not use the new type parameter syntax,
            # this would instead refer to the global variable 'T'
            self.T_3: T

            # V refers to the type parameter scoped to class 'Outer';
            self.T_4: V