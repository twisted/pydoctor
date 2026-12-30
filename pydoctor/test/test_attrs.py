import re
import sys
from typing import Optional, Type

from pydoctor import epydoc2stan, model
from pydoctor.extensions import attrs
from pydoctor.stanutils import flatten_text
from pydoctor.node2stan import gettext
from pydoctor.templatewriter import pages
from pydoctor.test import CapSys

from pydoctor.test.test_astbuilder import fromText, AttrsSystem, type2str

import pytest

attrs_systemcls_param = pytest.mark.parametrize(
    'systemcls', (model.System, # system with all extensions enalbed
                  AttrsSystem, # system with attrs extension only
                 ))

def assert_constructor(cls:model.Documentable, sig:str, 
                       shortsig:Optional[str]=None) -> None:
    assert isinstance(cls, attrs.AttrsLikeClass)
    assert cls._cls_type != attrs.ClassType.REGULAR
    constructor = cls.contents['__init__']
    assert isinstance(constructor, model.Function)
    assert flatten_text(pages.format_signature(constructor)).replace(' ','') == sig.replace(' ','')
    if shortsig:
        assert epydoc2stan.format_constructor_short_text(constructor, forclass=cls) == shortsig


@attrs_systemcls_param
def test_attrs_attrib_type(systemcls: Type[model.System]) -> None:
    """An attr.ib's "type" or "default" argument is used as an alternative
    type annotation.
    """
    mod = fromText('''
    import attr
    from attr import attrib
    @attr.s
    class C:
        a = attr.ib(type=int)
        b = attrib(type=int)
        c = attr.ib(type='C')
        d = attr.ib(default=True)
        e = attr.ib(123)
    ''', modname='test', systemcls=systemcls)
    C = mod.contents['C']

    A = C.contents['a']
    B = C.contents['b']
    _C = C.contents['c']
    D = C.contents['d']
    E = C.contents['e']

    assert isinstance(A, model.Attribute)
    assert isinstance(B, model.Attribute)
    assert isinstance(_C, model.Attribute)
    assert isinstance(D, model.Attribute)
    assert isinstance(E, model.Attribute)

    assert type2str(A.annotation) == 'int'
    assert type2str(B.annotation) == 'int'
    assert type2str(_C.annotation) == 'C'
    assert type2str(D.annotation) == 'bool'
    assert type2str(E.annotation) == 'int'

@attrs_systemcls_param
def test_attrs_attrib_instance(systemcls: Type[model.System]) -> None:
    """An attr.ib attribute is classified as an instance variable."""
    mod = fromText('''
    import attr
    @attr.s
    class C:
        a = attr.ib(type=int)
    ''', modname='test', systemcls=systemcls)
    C = mod.contents['C']
    assert C.contents['a'].kind is model.DocumentableKind.INSTANCE_VARIABLE

@attrs_systemcls_param
def test_attrs_attrib_badargs(systemcls: Type[model.System], capsys: CapSys) -> None:
    """."""
    fromText('''
    import attr
    @attr.s
    class C:
        a = attr.ib(nosuchargument='bad')
    ''', modname='test', systemcls=systemcls)
    captured = capsys.readouterr().out
    assert captured == (
        'test:5: Invalid arguments for attr.ib(): got an unexpected keyword argument "nosuchargument"\n'
        )

@attrs_systemcls_param
def test_attrs_auto_instance(systemcls: Type[model.System]) -> None:
    """Attrs auto-attributes are classified as instance variables."""
    mod = fromText('''
    from typing import ClassVar
    import attr
    @attr.s(auto_attribs=True)
    class C:
        a: int
        b: bool = False
        c: ClassVar[str]  # explicit class variable
        d = 123  # ignored by auto_attribs because no annotation
    ''', modname='test', systemcls=systemcls)
    C = mod.contents['C']
    assert isinstance(C, attrs.AttrsLikeClass)
    assert C._cls_options['auto_attribs'] == True
    assert C.contents['a'].kind is model.DocumentableKind.INSTANCE_VARIABLE
    assert C.contents['b'].kind is model.DocumentableKind.INSTANCE_VARIABLE
    assert C.contents['c'].kind is model.DocumentableKind.CLASS_VARIABLE
    assert C.contents['d'].kind is model.DocumentableKind.CLASS_VARIABLE

@attrs_systemcls_param
def test_attrs_args(systemcls: Type[model.System], capsys: CapSys) -> None:
    """Non-existing arguments and invalid values to recognized arguments are
    rejected with a warning.
    """
    fromText('''
    import attr

    @attr.s()
    class C0: ...

    @attr.s(repr=False)
    class C1: ...

    @attr.s(auto_attribzzz=True)
    class C2: ...

    @attr.s(auto_attribs=not False)
    class C3: ...

    @attr.s(auto_attribs=1)
    class C4: ...
    ''', modname='test', systemcls=systemcls)
    captured = capsys.readouterr().out
    assert captured == (
        'test:10: Invalid arguments for attr.s(): got an unexpected keyword argument "auto_attribzzz"\n'
        'test:13: Unable to figure out value for "auto_attribs" argument, maybe too complex\n'
        'test:16: Value for "auto_attribs" argument has type "int", expected "bool"\n'
        )

@attrs_systemcls_param
def test_attrs_constructor_method_infer_arg_types(systemcls: Type[model.System], capsys: CapSys) -> None:
    src = '''\
    @attr.s
    class C(object):
        c = attr.ib(default=100)
        x = attr.ib(default=1)
        b = attr.ib(default=23)

    @attr.s(init=False)
    class D(C):
        a = attr.ib(default=42)
        x = attr.ib(default=2)
        d = attr.ib(default=3.14)
    '''
    mod = fromText(src, systemcls=systemcls)
    assert capsys.readouterr().out == ''
    C = mod.contents['C']
    assert isinstance(C, attrs.AttrsLikeClass)
    assert C._cls_options['init'] is None
    D = mod.contents['D']
    assert isinstance(D, attrs.AttrsLikeClass)
    assert D._cls_options['init'] is False

    assert_constructor(C, '(self, c: int = 100, x: int = 1, b: int = 23)', 'C(c, x, b)')

# Test case for auto_attribs with defaults
@attrs_systemcls_param
def test_attrs_constructor_auto_attribs(systemcls: Type[model.System]) -> None:
    src = '''\
    import attr
    @attr.s(auto_attribs=True)
    class C:
        a: int
        b: str = "default"
    '''
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['C'], '(self, a: int, b: str = \'default\')')

# Test case for kw_only
@attrs_systemcls_param
def test_attrs_constructor_kw_only(systemcls: Type[model.System]) -> None:
    src = '''\
    import attr
    @attr.s(kw_only=True)
    class C:
        a = attr.ib()
        b: str = attr.ib()
    '''
    mod = fromText(src, systemcls=systemcls)
    C = mod.contents['C']
    assert isinstance(C, attrs.AttrsLikeClass)
    assert C._cls_options['kw_only'] is True
    assert C._cls_options['init'] is None
    assert_constructor(C, '(self, *, a, b: str)')

# Test case for default factory
@attrs_systemcls_param
def test_attrs_constructor_factory(systemcls: Type[model.System]) -> None:
    src = '''\
    import attr
    @attr.s(auto_attribs=True)
    class C:
        a: int = attr.ib(factory=lambda:False)
        b: str = attr.Factory(str)
        c: list = attr.ib(default=attr.Factory(list))
    '''
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['C'], '(self, a: int = ..., b: str = str(), c: list = list())')
    
@attrs_systemcls_param
def test_attrs_constructor_factory_no_annotations(systemcls: Type[model.System]) -> None:
    src = '''\
    import attr
    @attr.s
    class C:
        a = attr.ib(factory=list)
        b = attr.ib(default=attr.Factory(list))
    '''
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['C'], '(self, a: list = list(), b: list = list())')

# Test case for init=False:
@attrs_systemcls_param
def test_attrs_no_constructor(systemcls: Type[model.System]) -> None:
    src = '''\
    import attr
    @attr.s(init=False)
    class C:
        a: int = attr.ib()
        b: str = attr.ib()
    '''
    mod = fromText(src, systemcls=systemcls)
    C = mod.contents['C']
    assert C.contents.get('__init__') is None

# Test case for single inheritance:
@attrs_systemcls_param
def test_attrs_constructor_single_inheritance(systemcls: Type[model.System]) -> None:
    src = '''\
    import attr
    @attr.s(auto_attribs=True)
    class Base:
        a: int

    @attr.s(auto_attribs=True)
    class Derived(Base):
        b: str
    '''
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['Derived'], '(self, a: int, b: str)', 'Derived(a, b)')

# Test case for multiple inheritance:
@attrs_systemcls_param
def test_attrs_constructor_multiple_inheritance(systemcls: Type[model.System]) -> None:
    src = '''\
    import attr
    @attr.s(auto_attribs=True)
    class Base1:
        a: int

    @attr.s(auto_attribs=True)
    class Base2:
        b: str

    @attr.s(auto_attribs=True)
    class Derived(Base1, Base2):
        c: float
    '''
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['Derived'], '(self, b: str, a: int, c: float)', 'Derived(b, a, c)')

# Test case for inheritance with overridden attributes:
@attrs_systemcls_param
def test_attrs_constructor_single_inheritance_overridden_attribute(systemcls: Type[model.System]) -> None:
    src = '''\
    import attr
    @attr.s(auto_attribs=True)
    class Base:
        a: int
        b: str = "default"

    @attr.s(auto_attribs=True)
    class Derived(Base):
        b: str = "overridden"
        c: float = 3.14
    '''
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['Derived'], '(self, a: int, b: str = \'overridden\', c: float = 3.14)', 'Derived(a, b, c)')

@attrs_systemcls_param
def test_attrs_constructor_single_inheritance_traverse_subclasses(systemcls: Type[model.System]) -> None:
    src = '''\
    import attr
    @attr.s(auto_attribs=True)
    class FieldDesc:
        name: Optional[str] = None
        type: Optional[Tag] = None
        body: Optional[Tag] = None

    @attr.s(auto_attribs=True)
    class _SignatureDesc(FieldDesc):
        type_origin: Optional[object] = None

    @attr.s(auto_attribs=True)
    class ReturnDesc(_SignatureDesc):...
    '''

    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['ReturnDesc'], 
                       '(self, name: Optional[str] = None, type: Optional[Tag] = None, body: Optional[Tag] = None, type_origin: Optional[object] = None)',
                       'ReturnDesc(name, type, body, type_origin)')

# Test case with attr.ib(init=False):
@attrs_systemcls_param
def test_attrs_constructor_attribute_init_False(systemcls: Type[model.System]) -> None:
    src = '''\
    import attr
    @attr.s(auto_attribs=True)
    class MyClass:
        a: int
        b: str = attr.ib(init=False)
    '''
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['MyClass'], '(self, a: int)')

# Test case with attr.ib(kw_only=True):
@attrs_systemcls_param
def test_attrs_constructor_attribute_kw_only_reorder(systemcls: Type[model.System], capsys:CapSys) -> None:
    src = '''\
    import attr
    @attr.s(auto_attribs=True)
    class MyClass:
        a: int
        b: str = attr.ib(kw_only=True)
        c: float
    '''
    mod = fromText(src, systemcls=systemcls)
    assert not capsys.readouterr().out
    assert_constructor(mod.contents['MyClass'], '(self, a: int, c: float, *, b: str)')

@attrs_systemcls_param
def test_converter_init_annotation(systemcls:Type[model.System]) -> None:
    src = '''\
    import attr

    class Stuff:
        ...

    def convert_to_upper(value: object) -> str:
        return str(value).upper()

    @attr.s
    class MyClass:
        name: str = attr.ib(converter=convert_to_upper)
        st:Stuff = attr.ib(converter=Stuff)
        age:int = attr.ib(converter=int)
    '''

    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['MyClass'], '(self, name: object, st: Stuff, age: object)')

@attrs_systemcls_param
def test_auto_detect_init(systemcls:Type[model.System]) -> None:
    src = '''\
    import attr

    @attr.s(auto_detect=True, auto_attribs=True)
    class MyClass:
        a: int
        b: str

        def __init__(self):
            self.a = 1
            self.b = 0

        '''
    
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['MyClass'], '(self)')

@attrs_systemcls_param
def test_auto_detect_init_new_APIs(systemcls:Type[model.System]) -> None:
    src = '''\
    import attr

    @attr.define
    class MyClass:
        a: int
        b: str

        def __init__(self):
            self.a = 1
            self.b = 0

        '''
    
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['MyClass'], '(self)')

@attrs_systemcls_param
def test_auto_detect_is_False_init_overriden(systemcls:Type[model.System]) -> None:
    src = '''\
    import attr

    @attr.s(auto_detect=False, auto_attribs=True)
    class MyClass:
        a: int
        b: str

        def __init__(self):
            self.a = 1
            self.b = 0

        '''
    
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['MyClass'], '(self, a: int, b: str)')

@attrs_systemcls_param
def test_auto_detect_is_True_init_is_True(systemcls:Type[model.System]) -> None:
    # Passing ``True`` or ``False`` to *init*, *repr*, *eq*, *order*,
    #     *cmp*, or *hash* overrides whatever *auto_detect* would determine.
    
    src = '''\
    import attr

    @attr.s(auto_detect=True, auto_attribs=True, init=True)
    class MyClass:
        a: int
        b: str

        def __init__(self):
            self.a = 1
            self.b = 0

        '''
    
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['MyClass'], '(self, a: int, b: str)')

@attrs_systemcls_param
def test_field_keyword_only_inherited_parameters(systemcls:Type[model.System]) -> None:
    src = '''\
    import attr
    @attr.s
    class A:
        a = attr.ib(default=0)
    @attr.s
    class B(A):
        b = attr.ib(kw_only=True)
        '''
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['B'], '(self, a: int = 0, *, b)')



@attrs_systemcls_param
def test_class_keyword_only_inherited_parameters(systemcls:Type[model.System]) -> None:
    # see https://github.com/python-attrs/attrs/commit/123df6704176d1981cf0d8f15a5021f4e2ce01ed
    src = '''\
    import attr
    @attr.s
    class A:
        a = attr.ib(default=0)
    @attr.s(kw_only=True)
    class B(A):
        b = attr.ib()
        '''
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['A'], '(self, a: int = 0)')
    assert_constructor(mod.contents['B'], '(self, *, a: int = 0, b)', 'B(a, b)')

    src = '''\
    import attr
    @attr.s(auto_attribs=True)
    class A:
        a:int
    @attr.s(auto_attribs=True, kw_only=True)
    class B(A):
        b:int
    '''
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['A'], '(self, a: int)')
    assert_constructor(mod.contents['B'], '(self, *, a: int, b: int)', 'B(a, b)')

@attrs_systemcls_param
def test_attrs_new_APIs_autodetect_auto_attribs_is_True(systemcls:Type[model.System]) -> None:
    src = '''\
    import attrs as attr

    @attr.define(auto_attribs=None)
    class MyClass:
        a: int
        b: str = attr.field(default=attr.Factory(str))
    '''
    mod = fromText(src, systemcls=systemcls)
    assert mod.contents['MyClass']._cls_options['auto_attribs']==True #type:ignore
    assert_constructor(mod.contents['MyClass'], '(self, a: int, b: str = str())')

    mod = fromText(src.replace('@attr.define(auto_attribs=None)', '@attr.define'), systemcls=systemcls)
    assert mod.contents['MyClass']._cls_options['auto_attribs']==True #type:ignore
    assert_constructor(mod.contents['MyClass'], '(self, a: int, b: str = str())')

    mod = fromText(src.replace('@attr.define(auto_attribs=None)', '@attr.mutable'), systemcls=systemcls)
    assert mod.contents['MyClass']._cls_options['auto_attribs']==True #type:ignore
    assert_constructor(mod.contents['MyClass'], '(self, a: int, b: str = str())')

    mod = fromText(src.replace('@attr.define', '@attr.mutable'), systemcls=systemcls)
    assert mod.contents['MyClass']._cls_options['auto_attribs']==True #type:ignore
    assert_constructor(mod.contents['MyClass'], '(self, a: int, b: str = str())')

    mod = fromText(src.replace('@attr.define(auto_attribs=None)', '@attr.frozen'), systemcls=systemcls)
    assert mod.contents['MyClass']._cls_options['auto_attribs']==True #type:ignore
    assert_constructor(mod.contents['MyClass'], '(self, a: int, b: str = str())')

    mod = fromText(src.replace('@attr.define', '@attr.frozen'), systemcls=systemcls)
    assert mod.contents['MyClass']._cls_options['auto_attribs']==True #type:ignore
    assert_constructor(mod.contents['MyClass'], '(self, a: int, b: str = str())')

    # older namespace

    mod = fromText(src.replace('import attrs as attr', 'import attr'), systemcls=systemcls)
    assert_constructor(mod.contents['MyClass'], '(self, a: int, b: str = str())')

    mod = fromText(src.replace('@attr.define(auto_attribs=None)', '@attr.define').replace('import attrs as attr', 'import attr'), systemcls=systemcls)
    assert_constructor(mod.contents['MyClass'], '(self, a: int, b: str = str())')

    mod = fromText(src.replace('@attr.define(auto_attribs=None)', '@attr.mutable').replace('import attrs as attr', 'import attr'), systemcls=systemcls)
    assert_constructor(mod.contents['MyClass'], '(self, a: int, b: str = str())')

    mod = fromText(src.replace('@attr.define', '@attr.mutable').replace('import attrs as attr', 'import attr'), systemcls=systemcls)
    assert_constructor(mod.contents['MyClass'], '(self, a: int, b: str = str())')

    mod = fromText(src.replace('@attr.define(auto_attribs=None)', '@attr.frozen').replace('import attrs as attr', 'import attr'), systemcls=systemcls)
    assert_constructor(mod.contents['MyClass'], '(self, a: int, b: str = str())')

    mod = fromText(src.replace('@attr.define', '@attr.frozen').replace('import attrs as attr', 'import attr'), systemcls=systemcls)
    assert_constructor(mod.contents['MyClass'], '(self, a: int, b: str = str())')

@attrs_systemcls_param
def test_attrs_new_APIs_autodetect_auto_attribs_is_False(systemcls:Type[model.System]) -> None:
    src = '''\
    import attrs as attr

    @attr.define
    class MyClass:
        a: int
        b = attr.field(factory=set)
        c = 42
    '''
    mod = fromText(src, systemcls=systemcls)
    assert mod.contents['MyClass']._cls_options['auto_attribs']==False #type:ignore
    assert_constructor(mod.contents['MyClass'], '(self, b: set = set())')

@attrs_systemcls_param
def test_attrs_duplicate_param(systemcls: Type[model.System]) -> None:
    src = '''\
    import attr
    @attr.s(auto_attribs=True)
    class MyClass:
        a: int

    if int('36'):
        @attr.s(auto_attribs=True)
        class MyClass:
            a: int
        
    '''
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['MyClass'], '(self, a: int)')

@pytest.mark.skipif(sys.version_info < (3, 8), reason="type comment requires python 3.8 or later")
@attrs_systemcls_param
def test_type_comment_wins_over_factory_annotation(systemcls: Type[model.System]) -> None:
    src = '''\
    from typing import List
    import attr

    @attr.s
    class SomeClass:

        a_number = attr.ib(default=42)
        """One number."""

        list_of_numbers = attr.ib(factory=list)  # type: list[int]
        """Multiple numbers."""    
    '''

    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['SomeClass'], '(self, a_number: int = 42, list_of_numbers: list[int] = list())')

@attrs_systemcls_param
def test_attrs_alias_param(systemcls: type[model.System]) -> None:
    src = '''\
    from attrs import define, field
    @define
    class C:
        _x: int = field(alias="_x")
    '''
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['C'], '(self, _x: int)')

@attrs_systemcls_param
def test_docstring_generated(systemcls: Type[model.System]) -> None:
    src = '''\
    from typing import List
    import pathlib
    import attr

    def convert_paths(p:List[str]) -> List[pathlib.Path]:
        return [pathlib.Path(s) for s in p]

    @attr.s(auto_attribs=True)
    class Base:
        a: int

    @attr.s(auto_attribs=True, kw_only=True)
    class SomeClass(Base):
        a_number:int=42; "docstring of number A"
        list_of_numbers:List[int] = attr.ib(factory=list); "List of ints"
        converted_paths:List[pathlib.Path] = attr.ib(converter=convert_paths, factory=list); "Uses a converter"
    '''

    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['SomeClass'], '(self, *, a: int, a_number: int = 42, list_of_numbers: list[int] = list(), converted_paths: list[str] = list())')
    
    __init__ = mod.contents['SomeClass'].contents['__init__']
    assert re.match(
        'This method is generated by attrs.', 
        ''.join(gettext(__init__.parsed_docstring.fields[-1].body().to_node()))) # type:ignore
    assert re.match(
            'Initialize a new instance of SomeClass.', 
            ''.join(gettext(__init__.parsed_docstring.to_node()))) # type:ignore
    assert len(__init__.parsed_docstring.fields)==4 # type:ignore
    assert re.match(
        r'''docstring of number A\sattr.ib\(factory=list\)List of ints\sattr.ib\(converter=convert_paths, factory=list\)Uses a converter''',
        ' '.join(text for text in (''.join(gettext(f.body().to_node())) for f in __init__.parsed_docstring.fields)) # type:ignore
    )

@attrs_systemcls_param
def test_docstring_generated_dataclass(systemcls: Type[model.System]) -> None:
    src = '''\
    from dataclasses import dataclass

    @dataclass
    class SomeClass:
        a: int
        b: str
    '''

    mod = fromText(src, systemcls=systemcls)
    
    __init__ = mod.contents['SomeClass'].contents['__init__']
    assert re.match(
        'Initialize a new instance of SomeClass.', 
        ''.join(gettext(__init__.parsed_docstring.to_node()))) # type:ignore
    
    assert re.match(
        'This method is generated by dataclass.', 
        ''.join(gettext(__init__.parsed_docstring.fields[-1].body().to_node()))) # type:ignore

@attrs_systemcls_param
def test_define_type_comment_not_auto_attribs(systemcls: Type[model.System]) -> None:
    # this should be interpreted as using auto_attribs=False
    src='''\
    import attr
    @attr.define
    class A:
        a = 0 #type:int'''
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['A'], '(self)')

@attrs_systemcls_param
def test_dataclass_basic(systemcls: Type[model.System]) -> None:
    src = '''\
    import dataclasses

    @dataclasses.dataclass
    class C:
        x: int
        y: int
    '''
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['C'], '(self, x: int, y: int)')

@attrs_systemcls_param
def test_dataclass_defaults(systemcls: Type[model.System]) -> None:
    src = '''\
    from dataclasses import dataclass

    @dataclass
    class C:
        name: str
        age: int = 30
    '''
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['C'], '(self, name: str, age: int = 30)')

@attrs_systemcls_param
def test_dataclass_initvar_is_constructor_only(systemcls: Type[model.System]) -> None:
    src = '''\
    import dataclasses
    from dataclasses import InitVar
    from typing import ClassVar

    @dataclasses.dataclass
    class C:
        regular: bool
        bare: InitVar
        qualified: dataclasses.InitVar[str]
        imported: InitVar[bytes]
        defaulted: dataclasses.InitVar[int] = 3
        classvar: ClassVar[str] = 'shared'
    '''
    mod = fromText(src, systemcls=systemcls)
    klass = mod.contents['C']
    assert_constructor(
        klass,
        "(self, regular: bool, bare, qualified: str, imported: bytes, defaulted: int = 3)",
    )
    assert klass.contents['regular'].kind is model.DocumentableKind.INSTANCE_VARIABLE
    assert klass.contents['classvar'].kind is model.DocumentableKind.CLASS_VARIABLE
    assert 'bare' not in klass.contents
    assert 'qualified' not in klass.contents
    assert 'imported' not in klass.contents
    assert 'defaulted' not in klass.contents

@attrs_systemcls_param
def test_dataclass_initvar_is_not_an_instance_attribute(systemcls: Type[model.System]) -> None:
    src = '''\
    import dataclasses

    @dataclasses.dataclass
    class C:
        without_default: dataclasses.InitVar[str]
        with_default: dataclasses.InitVar[int] = 3
    '''
    mod = fromText(src, systemcls=systemcls)
    klass = mod.contents['C']
    for name in ('without_default', 'with_default'):
        assert name not in klass.contents

@attrs_systemcls_param
def test_dataclass_initvar_kw_only(systemcls: Type[model.System]) -> None:
    src = '''\
    import dataclasses

    @dataclasses.dataclass
    class C:
        first: int
        secret: dataclasses.InitVar[str] = dataclasses.field(
            kw_only=True, default='hidden')
        second: int
    '''
    mod = fromText(src, systemcls=systemcls)
    klass = mod.contents['C']
    assert_constructor(klass, "(self, first: int, second: int, *, secret: str = 'hidden')")
    assert 'secret' not in klass.contents

@attrs_systemcls_param
def test_dataclass_initvar_constructor_inheritance(systemcls: Type[model.System]) -> None:
    src = '''\
    import dataclasses
    from dataclasses import InitVar

    @dataclasses.dataclass
    class Base:
        context: InitVar[str]

    @dataclasses.dataclass
    class Derived(Base):
        value: int
    '''
    mod = fromText(src, systemcls=systemcls)
    
    derived = mod.contents['Derived']
    assert_constructor(derived, '(self, context: str, value: int)')
    assert 'context' not in derived.contents
    base = mod.contents['Base']
    assert 'context' not in base.contents

@attrs_systemcls_param
def test_dataclass_kw_only(systemcls: Type[model.System]) -> None:
    src = '''\
    import dataclasses

    @dataclasses.dataclass(kw_only=True)
    class C:
        title: str
        author: str
        year: int
        price: float
        total_pages: int = 0
    '''
    mod = fromText(src, systemcls=systemcls)
    klass = mod.contents['C']
    assert_constructor(klass, '(self, *, title: str, author: str, year: int, price: float, total_pages: int = 0)')

@attrs_systemcls_param
def test_dataclass_kw_only_flag(systemcls: Type[model.System]) -> None:
    src = '''\
    import dataclasses

    @dataclasses.dataclass
    class C:
        _: dataclasses.KW_ONLY
        title: str
        author: str
        year: int
        price: float
        total_pages: int = 0
    '''
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['C'], '(self, *, title: str, author: str, year: int, price: float, total_pages: int = 0)')

@attrs_systemcls_param
def test_dataclass_factory(systemcls: Type[model.System]) -> None:
    src = '''\
    import dataclasses

    @dataclasses.dataclass
    class C:
        width: int
        height: int
    '''
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['C'], '(self, width: int, height: int)')

@attrs_systemcls_param
def test_dataclass_no_constructor(systemcls: Type[model.System]) -> None:
    src = '''\
    import dataclasses
    @dataclasses.dataclass(init=False)
    class C:
        a: int
        b: str
    '''
    mod = fromText(src, systemcls=systemcls)
    C = mod.contents['C']
    assert '__init__' not in C.contents

# Test case for dataclass with single inheritance:
@attrs_systemcls_param
def test_dataclass_constructor_single_inheritance(systemcls: Type[model.System]) -> None:
    src = '''\
    import dataclasses
    @dataclasses.dataclass
    class Base:
        a: int
    @dataclasses.dataclass
    class Derived(Base):
        b: str
    '''
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['Derived'], '(self, a: int, b: str)', 'Derived(a, b)')

# Test case for dataclass with multiple inheritance:
@attrs_systemcls_param
def test_dataclass_constructor_multiple_inheritance(systemcls: Type[model.System]) -> None:
    src = '''\
    import dataclasses
    @dataclasses.dataclass
    class Base1:
        a: int
    @dataclasses.dataclass
    class Base2:
        b: str
    @dataclasses.dataclass
    class Derived(Base1, Base2):
        c: float
    '''
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['Derived'], '(self, b: str, a: int, c: float)', 'Derived(b, a, c)')

# Test case for dataclass with overridden attributes:
@attrs_systemcls_param
def test_dataclass_constructor_single_inheritance_overridden_attribute(systemcls: Type[model.System]) -> None:
    src = '''\
    import dataclasses
    @dataclasses.dataclass
    class Base:
        a: int
        b: str = "default"
    @dataclasses.dataclass
    class Derived(Base):
        b: str = "overridden"
        c: float = 3.14
    '''
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['Derived'], '(self, a: int, b: str = \'overridden\', c: float = 3.14)', 'Derived(a, b, c)')

@attrs_systemcls_param
def test_dataclass_constructor_single_inheritance_traverse_subclasses(systemcls: Type[model.System]) -> None:
    src = '''\
    import dataclasses
    @dataclasses.dataclass
    class FieldDesc:
        name: Optional[str] = None
        type: Optional[Tag] = None
        body: Optional[Tag] = None
    @dataclasses.dataclass
    class _SignatureDesc(FieldDesc):
        type_origin: Optional[object] = None
    @dataclasses.dataclass
    class ReturnDesc(_SignatureDesc):...
    '''

    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['ReturnDesc'], 
                       '(self, name: Optional[str] = None, type: Optional[Tag] = None, body: Optional[Tag] = None, type_origin: Optional[object] = None)',
                       'ReturnDesc(name, type, body, type_origin)')

# Test case with dataclass field having init=False:
@attrs_systemcls_param
def test_dataclass_constructor_attribute_init_False(systemcls: Type[model.System]) -> None:
    src = '''\
    import dataclasses
    @dataclasses.dataclass
    class MyClass:
        a: int
        b: str = dataclasses.field(init=False)
    '''
    mod = fromText(src, systemcls=systemcls)
    assert_constructor(mod.contents['MyClass'], '(self, a: int)')

# Test case with dataclass field having kw_only=True:
@attrs_systemcls_param
def test_dataclass_constructor_attribute_kw_only_reorder(systemcls: Type[model.System], capsys:CapSys) -> None:
    src = '''\
    import dataclasses
    @dataclasses.dataclass
    class MyClass:
        a: int
        b: str = dataclasses.field(kw_only=True)
        c: float
    '''
    mod = fromText(src, systemcls=systemcls)
    assert not capsys.readouterr().out
    assert_constructor(mod.contents['MyClass'], '(self, a: int, c: float, *, b: str)')

@attrs_systemcls_param
def test_dataclass_constructor_kw_only_reordering_with_inheritence(systemcls: Type[model.System], capsys:CapSys) -> None:
    # see https://docs.python.org/3/library/dataclasses.html#re-ordering-of-keyword-only-parameters-in-init
    src = '''\
    import dataclasses

    @dataclasses.dataclass
    class Base:
        x: Any = 15.0
        y: int = dataclasses.field(kw_only=True, default=0)
        w: int = dataclasses.field(kw_only=True, default=1)

    @dataclasses.dataclass
    class MyClass(Base):
        z: int = 10
        t: int = dataclasses.field(kw_only=True, default=0)
    '''
    mod = fromText(src, systemcls=systemcls)
    assert not capsys.readouterr().out
    assert_constructor(mod.contents['MyClass'], '(self, x: Any = 15.0, z: int = 10, *, y: int = 0, w: int = 1, t: int = 0)')

@attrs_systemcls_param
def test_attrs_class_else_branch(systemcls: Type[model.System]) -> None:
    
    mod = fromText('''
    import attr
    foo = bar = lambda:False
    
    if foo():
        pass
    else:
        @attr.s
        class C:
            if bar():
                pass
            else:
                var = attr.ib()
    ''', systemcls=systemcls)

    var = mod.contents['C'].contents['var']
    assert var.kind is model.DocumentableKind.INSTANCE_VARIABLE

@attrs_systemcls_param
def test_attrs_default_value_is_not_considered_an_alias(systemcls: Type[model.System]) -> None:
    mod = fromText('''
    import attrs
    from mod import Something
    @attrs.define
    class C:
        a: x = Something
    ''', systemcls=systemcls)

    C = mod.contents['C']
    assert isinstance(C, attrs.AttrsLikeClass)
    assert C._cls_options['auto_attribs'] == True
    a = C.contents['a']
    assert isinstance(a, model.Attribute)
    assert a.kind is model.DocumentableKind.INSTANCE_VARIABLE
