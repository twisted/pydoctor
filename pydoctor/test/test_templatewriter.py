import datetime
from io import BytesIO
import re
import sys
from typing import Callable, Union, cast, Type, TYPE_CHECKING
import pytest
import warnings
import tempfile
import os
from pathlib import Path, PurePath

from pydoctor import model, templatewriter, stanutils, __version__, epydoc2stan
from pydoctor.templatewriter import (FailedToCreateTemplate, StaticTemplate, pages, writer, util,
                                     TemplateLookup, Template, 
                                     HtmlTemplate, UnsupportedTemplateVersion, 
                                     OverrideTemplateNotAllowed)
from pydoctor.templatewriter.pages.table import ChildTable
from pydoctor.templatewriter.pages.attributechild import AttributeChild
from pydoctor.templatewriter.summary import isClassNodePrivate, isPrivate, moduleSummary, ClassIndexPage
from pydoctor.test.test_astbuilder import fromText, systemcls_param
from pydoctor.test.test_packages import processPackage, testpackages
from pydoctor.test.test_epydoc2stan import InMemoryInventory
from pydoctor.test import CapSys
from pydoctor.themes import get_themes

if TYPE_CHECKING:
    from twisted.web.template import Flattenable
    # Newer APIs from importlib_resources should arrive to stdlib importlib.resources in Python 3.9.
    from importlib.resources.abc import Traversable
else:
    Traversable = object

import importlib.resources as importlib_resources

base_template_dir = importlib_resources.files("pydoctor.themes") / "base"

def _template_lookup(theme: str) -> TemplateLookup:
    tl = TemplateLookup(base_template_dir)
    if theme != 'base':
        tl.add_templatedir(importlib_resources.files("pydoctor.themes") / theme)
    return tl

theme_param = pytest.mark.parametrize('theme', list(get_themes()))

def filetext(path: Union[Path, Traversable]) -> str:
    with path.open('r', encoding='utf-8') as fobj:
        t = fobj.read()
    return t

def flatten(t: "Flattenable") -> str:
    io = BytesIO()
    writer.flattenToFile(io, t)
    return io.getvalue().decode()


def getHTMLOf(ob: model.Documentable, theme: str) -> str:
    wr = templatewriter.TemplateWriter(Path(), _template_lookup(theme))
    f = BytesIO()
    wr._writeDocsForOne(ob, f)
    return f.getvalue().decode()

def getHTMLOfAttribute(ob: model.Attribute, theme: str) -> str:
    assert isinstance(ob, model.Attribute)
    tlookup = _template_lookup(theme)
    stan = AttributeChild(util.DocGetter(), ob, [], 
        AttributeChild.lookup_loader(tlookup),)
    return flatten(stan)

@theme_param
def test_sidebar(theme: str) -> None:
    src = '''
    class C:

        def f(): ...
        def h(): ...
        
        class D:
            def l(): ...

    '''
    system = model.System(model.Options.from_args(
        ['--sidebar-expand-depth=3']))

    mod = fromText(src, modname='mod', system=system)
    
    mod_html = getHTMLOf(mod, theme)

    mod_parts = [
        '<a href="mod.C.html"',
        '<a href="mod.C.html#f"',
        '<a href="mod.C.html#h"',
        '<a href="mod.C.D.html"',
        '<a href="mod.C.D.html#l"',
    ]

    for p in mod_parts:
        assert p in mod_html, f"{p!r} not found in HTML: {mod_html}"
   
@theme_param
def test_sidebar_contents_all_private(theme: str) -> None:
    src = '''
    class C:
        # all functions are private
        def _f(): ...
        def _h(): ...
        
        class D:
            def l(): ...
    '''
    mod = fromText(src, modname='mod')
    class_html = getHTMLOf(mod.contents['C'], theme)
    assert 'class="childrenKindTitle private"' in class_html
    assert 'class="childrenKindTitle"' in class_html

    class2_html = getHTMLOf(mod.contents['C'].contents['D'], theme)
    assert 'class="childrenKindTitle"' in class2_html

@theme_param
def test_simple(theme: str) -> None:
    src = '''
    def f():
        """This is a docstring."""
    '''
    mod = fromText(src)
    v = getHTMLOf(mod.contents['f'], theme)
    assert 'This is a docstring' in v

@theme_param
def test_empty_table(theme: str) -> None:
    mod = fromText('')
    t = ChildTable(util.DocGetter(), mod, [], ChildTable.lookup_loader(_template_lookup(theme)))
    flattened = flatten(t)
    assert '<tr' not in flattened
    assert '<td' not in flattened

@theme_param
def test_nonempty_table(theme: str) -> None:
    mod = fromText('def f(): pass')
    t = ChildTable(util.DocGetter(), mod, mod.contents.values(), ChildTable.lookup_loader(_template_lookup(theme)))
    flattened = flatten(t)
    assert '<tr' in flattened
    assert '<td' in flattened

def test_rest_support() -> None:
    system = model.System()
    system.options.docformat = 'restructuredtext'
    system.options.verbosity = 4
    src = '''
    def f():
        """This is a docstring for f."""
    '''
    mod = fromText(src, system=system)
    html = getHTMLOf(mod.contents['f'], 'base')
    assert "<pre>" not in html

@theme_param
def test_document_code_in_init_module(theme: str) -> None:
    system = processPackage("codeininit")
    html = getHTMLOf(system.allobjects['codeininit'], theme)
    assert 'functionInInit' in html

@theme_param
def test_basic_package(tmp_path: Path, theme: str) -> None:
    system = processPackage("basic")
    w = writer.TemplateWriter(tmp_path, _template_lookup(theme))
    w.prepOutputDirectory()
    root, = system.rootobjects
    w._writeDocsFor(root)
    w.writeSummaryPages(system)
    w.writeLinks(system)
    for ob in system.allobjects.values():
        url = ob.url
        if '#' in url:
            url = url[:url.find('#')]
        assert (tmp_path / url).is_file()
    with open(tmp_path / 'basic.html', encoding='utf-8') as f:
        assert 'Package docstring' in f.read()

def test_hasdocstring() -> None:
    system = processPackage("basic")
    from pydoctor.templatewriter.summary import hasdocstring
    assert not hasdocstring(system.allobjects['basic._private_mod'])
    assert hasdocstring(system.allobjects['basic.mod.C.f'])
    sub_f = system.allobjects['basic.mod.D.f']
    assert hasdocstring(sub_f) and not sub_f.docstring

def test_missing_variable() -> None:
    mod = fromText('''
    """Module docstring.

    @type thisVariableDoesNotExist: Type for non-existent variable.
    """
    ''')
    html = getHTMLOf(mod, 'base')
    assert 'thisVariableDoesNotExist' not in html

@pytest.mark.parametrize(
    'className',
    ['NewClassThatMultiplyInherits', 
     'OldClassThatMultiplyInherits',
     'Diamond'],
)
@theme_param
def test_multipleInheritanceNewClass(className: str, theme: str) -> None:
    """
    A class that has multiple bases has all methods in its MRO
    rendered.
    """
    system = processPackage("multipleinheritance")

    cls = next(
        cls
        for cls in system.allobjects.values()
        if cls.name == className
    )

    assert isinstance(cls, model.Class)
    html = getHTMLOf(cls, theme)

    assert "methodA" in html
    assert "methodB" in html

    getob = system.allobjects.get

    if className == 'Diamond':
        assert util.class_members(cls) == [
            (
                (getob('multipleinheritance.mod.Diamond'),),
                [getob('multipleinheritance.mod.Diamond.newMethod')]
            ),
            (
                (getob('multipleinheritance.mod.OldClassThatMultiplyInherits'),
                 getob('multipleinheritance.mod.Diamond')),
                [getob('multipleinheritance.mod.OldClassThatMultiplyInherits.methodC')]
            ),
            (
                (getob('multipleinheritance.mod.OldBaseClassA'),
                getob('multipleinheritance.mod.OldClassThatMultiplyInherits'),
                getob('multipleinheritance.mod.Diamond')),
                [getob('multipleinheritance.mod.OldBaseClassA.methodA')]),
                ((getob('multipleinheritance.mod.OldBaseClassB'),
                getob('multipleinheritance.mod.OldBaseClassA'),
                getob('multipleinheritance.mod.OldClassThatMultiplyInherits'),
                getob('multipleinheritance.mod.Diamond')),
                [getob('multipleinheritance.mod.OldBaseClassB.methodB')]),
                ((getob('multipleinheritance.mod.CommonBase'),
                getob('multipleinheritance.mod.NewBaseClassB'),
                getob('multipleinheritance.mod.NewBaseClassA'),
                getob('multipleinheritance.mod.NewClassThatMultiplyInherits'),
                getob('multipleinheritance.mod.OldBaseClassB'),
                getob('multipleinheritance.mod.OldBaseClassA'),
                getob('multipleinheritance.mod.OldClassThatMultiplyInherits'),
                getob('multipleinheritance.mod.Diamond')),
                [getob('multipleinheritance.mod.CommonBase.fullName')]) ]

@theme_param
def test_html_template_version(theme: str) -> None:
    lookup = _template_lookup(theme)
    for template in lookup._templates.values():
        if isinstance(template, HtmlTemplate) and not len(template.text.strip()) == 0:
            assert template.version >= 1

def test_template_lookup_get_template() -> None:

    lookup = _template_lookup('base')

    here = Path(__file__).parent

    index = lookup.get_template('index.html')
    assert isinstance(index, HtmlTemplate)
    assert index.text == filetext(base_template_dir / 'index.html')

    lookup.add_template(HtmlTemplate(name='footer.html', 
                            text=filetext(here / 'testcustomtemplates' / 'faketemplate' / 'footer.html')))

    footer = lookup.get_template('footer.html')
    assert isinstance(footer, HtmlTemplate)
    assert footer.text == filetext(here / 'testcustomtemplates' / 'faketemplate' / 'footer.html')

    index2 = lookup.get_template('index.html')
    assert isinstance(index2, HtmlTemplate)
    assert index2.text == filetext(base_template_dir / 'index.html')

    lookup = _template_lookup('base')

    footer = lookup.get_template('footer.html')
    assert isinstance(footer, HtmlTemplate)
    assert footer.text == filetext(base_template_dir / 'footer.html')

    subheader = lookup.get_template('subheader.html')
    assert isinstance(subheader, HtmlTemplate)
    assert subheader.version == -1

    table = lookup.get_template('table.html')
    assert isinstance(table, HtmlTemplate)
    assert table.version == 1

@theme_param
def test_template_lookup_add_template_warns(theme: str) -> None:

    lookup = _template_lookup(theme)

    here = Path(__file__).parent

    with pytest.warns(UserWarning) as catch_warnings:
        with (here / 'testcustomtemplates' / 'faketemplate' / 'nav.html').open('r', encoding='utf-8') as fobj:
            lookup.add_template(HtmlTemplate(text=fobj.read(), name='nav.html'))
    assert len(catch_warnings) == 1, [str(w.message) for w in catch_warnings]
    assert "Your custom template 'nav.html' is out of date" in str(catch_warnings.pop().message)

    with pytest.warns(UserWarning) as catch_warnings:
        with (here / 'testcustomtemplates' / 'faketemplate' / 'table.html').open('r', encoding='utf-8') as fobj:
            lookup.add_template(HtmlTemplate(text=fobj.read(), name='table.html'))
    assert len(catch_warnings) == 1, [str(w.message) for w in catch_warnings]
    assert "Could not read 'table.html' template version" in str(catch_warnings.pop().message)

    with pytest.warns(UserWarning) as catch_warnings:
        with (here / 'testcustomtemplates' / 'faketemplate' / 'summary.html').open('r', encoding='utf-8') as fobj:
            lookup.add_template(HtmlTemplate(text=fobj.read(), name='summary.html'))
    assert len(catch_warnings) == 1, [str(w.message) for w in catch_warnings]
    assert "Could not read 'summary.html' template version" in str(catch_warnings.pop().message)

    with pytest.warns(UserWarning) as catch_warnings:
        lookup.add_templatedir(here / 'testcustomtemplates' / 'faketemplate')
    assert len(catch_warnings) == 2, [str(w.message) for w in catch_warnings]

@theme_param
def test_template_lookup_add_template_allok(theme: str) -> None:

    here = Path(__file__).parent

    with warnings.catch_warnings(record=True) as catch_warnings:
        warnings.simplefilter("always")
        lookup = _template_lookup(theme)
        lookup.add_templatedir(here / 'testcustomtemplates' / 'allok')
    assert len(catch_warnings) == 0, [str(w.message) for w in catch_warnings]

@theme_param
def test_template_lookup_add_template_raises(theme: str) -> None:

    here = Path(__file__).parent

    lookup = _template_lookup(theme)

    with pytest.raises(UnsupportedTemplateVersion):
        lookup.add_template(HtmlTemplate(name="nav.html", text="""
        <nav>
            <meta name="pydoctor-template-version" content="2050" />
        </nav>
        """))

    with pytest.raises(ValueError):
        lookup.add_template(HtmlTemplate(name="nav.html", text="<nav></nav><span> Words </span>"))
    
    with pytest.raises(OverrideTemplateNotAllowed):
        lookup.add_template(HtmlTemplate(name="apidocs.css", text="<nav></nav>"))

    with pytest.raises(OverrideTemplateNotAllowed):
        lookup.add_template(StaticTemplate(name="index.html", data=bytes()))

    lookup.add_templatedir(here / 'testcustomtemplates' / 'subfolders')

    with pytest.raises(OverrideTemplateNotAllowed):
        lookup.add_template(StaticTemplate('static', data=bytes()))
    with pytest.raises(OverrideTemplateNotAllowed):
        lookup.add_template(HtmlTemplate('static/fonts', text="<nav></nav>"))
    with pytest.raises(OverrideTemplateNotAllowed):
        lookup.add_template(HtmlTemplate('Static/Fonts', text="<nav></nav>"))
    # Should not fail
    lookup.add_template(StaticTemplate('tatic/fonts', data=bytes()))


def test_template_fromdir_fromfile_failure() -> None:

    here = Path(__file__).parent
    
    with pytest.raises(FailedToCreateTemplate):
        [t for t in Template.fromdir(here / 'testcustomtemplates' / 'thisfolderdonotexist')]
    
    template = Template.fromfile(here / 'testcustomtemplates' / 'subfolders', PurePath())
    assert not template

    template = Template.fromfile(here / 'testcustomtemplates' / 'thisfolderdonotexist', PurePath('whatever'))
    assert not template

def test_template() -> None:

    here = Path(__file__).parent

    js_template = Template.fromfile(here / 'testcustomtemplates' / 'faketemplate', PurePath('pydoctor.js'))
    html_template = Template.fromfile(here / 'testcustomtemplates' / 'faketemplate', PurePath('nav.html'))

    assert isinstance(js_template, StaticTemplate)
    assert isinstance(html_template, HtmlTemplate)

def test_template_subfolders_write(tmp_path: Path) -> None:
    here = Path(__file__).parent
    test_build_dir = tmp_path

    lookup = TemplateLookup(here / 'testcustomtemplates' / 'subfolders')

     # writes only the static template

    for t in lookup.templates:
        if isinstance(t, StaticTemplate):
            t.write(test_build_dir)

    assert test_build_dir.joinpath('static').is_dir()
    assert not test_build_dir.joinpath('atemplate.html').exists()
    assert test_build_dir.joinpath('static/info.svg').is_file()
    assert test_build_dir.joinpath('static/lol.svg').is_file()
    assert test_build_dir.joinpath('static/fonts').is_dir()
    assert test_build_dir.joinpath('static/fonts/bar.svg').is_file()
    assert test_build_dir.joinpath('static/fonts/foo.svg').is_file()

def test_template_subfolders_overrides() -> None:
    here = Path(__file__).parent

    lookup = TemplateLookup(here / 'testcustomtemplates' / 'subfolders')

    atemplate = lookup.get_template('atemplate.html')
    static_info = lookup.get_template('static/info.svg')
    static_lol = lookup.get_template('static/lol.svg')
    static_fonts_bar = lookup.get_template('static/fonts/bar.svg')
    static_fonts_foo = lookup.get_template('static/fonts/foo.svg')

    assert isinstance(atemplate, HtmlTemplate)
    assert isinstance(static_info, StaticTemplate)
    assert isinstance(static_lol, StaticTemplate)
    assert isinstance(static_fonts_bar, StaticTemplate)
    assert isinstance(static_fonts_foo, StaticTemplate)

    assert len(static_fonts_foo.data) == 0

    # Load subfolder contents that will override only one template: static/fonts/foo.svg
    lookup.add_templatedir(here / 'testcustomtemplates' / 'overridesubfolders')

    # test nothing changed
    atemplate = lookup.get_template('atemplate.html')
    static_info = lookup.get_template('static/info.svg')
    static_lol = lookup.get_template('static/lol.svg')
    static_fonts_bar = lookup.get_template('static/fonts/bar.svg')
    static_fonts_foo = lookup.get_template('static/fonts/foo.svg')

    assert isinstance(atemplate, HtmlTemplate)
    assert isinstance(static_info, StaticTemplate)
    assert isinstance(static_lol, StaticTemplate)
    assert isinstance(static_fonts_bar, StaticTemplate)
    assert isinstance(static_fonts_foo, StaticTemplate)

    # Except for the overriden file
    assert len(static_fonts_foo.data) > 0

def test_template_casing() -> None:
    
    here = Path(__file__).parent

    html_template1 = Template.fromfile(here / 'testcustomtemplates' / 'casing', PurePath('test1/nav.HTML'))
    html_template2 = Template.fromfile(here / 'testcustomtemplates' / 'casing', PurePath('test2/nav.Html'))
    html_template3 = Template.fromfile(here / 'testcustomtemplates' / 'casing', PurePath('test3/nav.htmL'))

    assert isinstance(html_template1, HtmlTemplate)
    assert isinstance(html_template2, HtmlTemplate)
    assert isinstance(html_template3, HtmlTemplate)

def test_templatelookup_casing() -> None:
    here = Path(__file__).parent

    lookup = TemplateLookup(here / 'testcustomtemplates' / 'casing' / 'test1')
    lookup.add_templatedir(here / 'testcustomtemplates' / 'casing' / 'test2')
    lookup.add_templatedir(here / 'testcustomtemplates' / 'casing' / 'test3')

    assert len(list(lookup.templates)) == 1

    lookup = TemplateLookup(here / 'testcustomtemplates' / 'subfolders')

    assert lookup.get_template('atemplate.html') == lookup.get_template('ATemplaTe.HTML')
    assert lookup.get_template('static/fonts/bar.svg') == lookup.get_template('StAtic/Fonts/BAr.svg')

    static_fonts_bar = lookup.get_template('static/fonts/bar.svg')
    assert static_fonts_bar.name == 'static/fonts/bar.svg'

    lookup.add_template(StaticTemplate('Static/Fonts/Bar.svg', bytes()))

    static_fonts_bar = lookup.get_template('static/fonts/bar.svg')
    assert static_fonts_bar.name == 'static/fonts/bar.svg' # the Template.name attribute has been changed by add_template()

def is_fs_case_sensitive() -> bool:
    # From https://stackoverflow.com/a/36580834
    with tempfile.NamedTemporaryFile(prefix='TmP') as tmp_file:
        return(not os.path.exists(tmp_file.name.lower()))

@pytest.mark.skipif(not is_fs_case_sensitive(), reason="This test requires a case sensitive file system.")
def test_template_subfolders_write_casing(tmp_path: Path) -> None:

    here = Path(__file__).parent
    test_build_dir = tmp_path

    lookup = TemplateLookup(here / 'testcustomtemplates' / 'subfolders')

    lookup.add_template(StaticTemplate('static/Info.svg', data=bytes()))
    lookup.add_template(StaticTemplate('Static/Fonts/Bar.svg', data=bytes()))

    # writes only the static template

    for t in lookup.templates:
        if isinstance(t, StaticTemplate):
            t.write(test_build_dir)

    assert test_build_dir.joinpath('static/info.svg').is_file()
    assert not test_build_dir.joinpath('static/Info.svg').is_file()

    assert not test_build_dir.joinpath('Static/Fonts').is_dir()
    assert test_build_dir.joinpath('static/fonts/bar.svg').is_file()

def test_template_buildtime_no_fmt_attr() -> None:
    """
    The public footer.html templates contain the fmt=... attribute for the buildtime,
    which is tested by test_commandline.py. Here we merely check to get the default fmt if
    the fmt=... attribute is not provided.
    """
    testDatetime = datetime.datetime(2011, 12, 13, 14, 15, 16)

    here = Path(__file__).parent
    footerTmpl = Template.fromfile(here / 'testcustomtemplates' / 'buildtime', PurePath("footer.html"))
    assert isinstance(footerTmpl, HtmlTemplate)
    
    footer = pages.Footer(testDatetime, footerTmpl.loader)
    text = flatten(footer)
    assert "|2011-12-13 14:15:16|" in text

@theme_param
def test_themes_template_versions(theme: str) -> None:
    """
    All our templates should be up to date.
    """
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        lookup = TemplateLookup(importlib_resources.files('pydoctor.themes') / 'base')
        lookup.add_templatedir(importlib_resources.files('pydoctor.themes') / theme)
        assert len(w) == 0, [str(_w) for _w in w]

@pytest.mark.parametrize('func', [isPrivate, isClassNodePrivate])
def test_isPrivate(func: Callable[[model.Class], bool]) -> None:
    """A documentable object is private if it is private itself or
    lives in a private context.
    """
    mod = fromText('''
    class Public:
        class Inner:
            pass
    class _Private:
        class Inner:
            pass
    ''')
    public = mod.contents['Public']
    assert not func(cast(model.Class, public))
    assert not func(cast(model.Class, public.contents['Inner']))
    private = mod.contents['_Private']
    assert func(cast(model.Class, private))
    assert func(cast(model.Class, private.contents['Inner']))


def test_isClassNodePrivate() -> None:
    """A node for a private class with public subclasses is considered public."""
    mod = fromText('''
    class _BaseForPublic:
        pass
    class _BaseForPrivate:
        pass
    class Public(_BaseForPublic):
        pass
    class _Private(_BaseForPrivate):
        pass
    ''')
    assert not isClassNodePrivate(cast(model.Class, mod.contents['Public']))
    assert isClassNodePrivate(cast(model.Class, mod.contents['_Private']))
    assert not isClassNodePrivate(cast(model.Class, mod.contents['_BaseForPublic']))
    assert isClassNodePrivate(cast(model.Class, mod.contents['_BaseForPrivate']))

@systemcls_param
def test_format_function_def_overloads(systemcls: Type[model.System]) -> None:
    mod = fromText("""
        from typing import overload, Union
        @overload
        def parse(s: str) -> str:
            ...
        @overload
        def parse(s: bytes) -> bytes:
            ...
        def parse(s: Union[str, bytes]) -> Union[str, bytes]:
            pass
        """, systemcls=systemcls)
    func = mod.contents['parse']
    assert isinstance(func, model.Function)
    
    # We intentionally remove spaces before comparing
    overloads_html = stanutils.flatten_text(list(pages.format_overloads(func))).replace(' ','')
    assert '''(s:str)->str:''' in overloads_html
    assert '''(s:bytes)->bytes:''' in overloads_html

    # Confirm the actual function definition is not rendered
    function_def_html = stanutils.flatten_text(list(pages.format_function_def(func.name, func.is_async, func)))
    assert function_def_html == ''

def test_format_signature() -> None:
    """Test C{pages.format_signature}. 
    
    @note: This test will need to be adapted one we include annotations inside signatures.
    """
    mod = fromText(r'''
    def func(a:Union[bytes, str]=_get_func_default(str), b:Any=re.compile(r'foo|bar'), *args:str, **kwargs:Any) -> Iterator[Union[str, bytes]]:
        ...
    ''')
    assert ("""(a:Union[bytes,str]=_get_func_default(str),b:Any=re.compile(r'foo|bar'),*args:str,**kwargs:Any)->Iterator[Union[str,bytes]]""") in \
        stanutils.flatten_text(pages.format_signature(cast(model.Function, mod.contents['func']))).replace(' ','')

def test_format_decorators() -> None:
    """Test C{pages.format_decorators}"""
    mod = fromText(r'''
    @string_decorator(set('\\/:*?"<>|\f\v\t\r\n'))
    @simple_decorator(max_examples=700, deadline=None, option=range(10))
    def func():
        ...
    ''')
    stan = stanutils.flatten(pages.format_decorators(cast(model.Function, mod.contents['func'])))
    assert stan == ("""<div><span class="decorator">"""
                    """@string_decorator(<wbr></wbr>set(<wbr></wbr><span class="rst-variable-quote">'</span>"""
                    r"""<span class="rst-variable-string">\\/:*?"&lt;&gt;|\f\v\t\r\n</span>"""
                    """<span class="rst-variable-quote">'</span>))<br /></span><span class="decorator">@simple_decorator"""
                    """(<wbr></wbr>max_examples=700, <wbr></wbr>deadline=None, <wbr></wbr>option=range(<wbr></wbr>10))<br />"""
                    """</span></div>""")


def test_compact_module_summary() -> None:
    system = model.System()

    top = fromText('', modname='top', is_package=True, system=system)
    for x in range(50):
        fromText('', parent_name='top', modname='sub' + str(x), system=system)

    ul = moduleSummary(top, '').children[-1]
    assert ul.tagName == 'ul'       # type: ignore
    assert len(ul.children) == 50   # type: ignore

    # the 51th module triggers the compact summary, no matter if it's a package or module
    fromText('', parent_name='top', modname='_yet_another_sub', system=system, is_package=True)

    ul = moduleSummary(top, '').children[-1]
    assert ul.tagName == 'ul'       # type: ignore
    assert len(ul.children) == 1    # type: ignore
    
    # test that the last module is private
    assert 'private' in ul.children[0].children[-1].attributes['class'] # type: ignore

    # for the compact summary no submodule (packages) may have further submodules
    fromText('', parent_name='top._yet_another_sub', modname='subsubmodule', system=system)

    ul = moduleSummary(top, '').children[-1]
    assert ul.tagName == 'ul'       # type: ignore
    assert len(ul.children) == 51   # type: ignore

@theme_param
def test_index_contains_infos(tmp_path: Path, theme: str) -> None:
    """
    Test if index.html contains the following informations:

        - meta generator tag
        - nav and links to modules, classes, names
        - link to the root packages
        - pydoctor github link in the footer
    """

    infos = (f'<meta name="generator" content="pydoctor {__version__}"',
              '<nav class="navbar',
              '<a href="moduleIndex.html"',
              '<a href="classIndex.html"',
              '<a href="nameIndex.html"',
              'Or start at one of the root packages:',
              '<code><a href="allgames.html" class="internal-link">allgames</a></code>',
              '<code><a href="basic.html" class="internal-link">basic</a></code>',
              '<a href="https://github.com/twisted/pydoctor/">pydoctor</a>',)

    system = model.System()
    builder = system.systemBuilder(system)
    builder.addModule(testpackages / "allgames")
    builder.addModule(testpackages / "basic")
    builder.buildModules()
    w = writer.TemplateWriter(tmp_path, _template_lookup(theme))
    w.writeSummaryPages(system)

    with open(tmp_path / 'index.html', encoding='utf-8') as f:
        page = f.read()
        for i in infos:
            assert i in page, page

@theme_param
def test_project_version_shown_in_footer(tmp_path: Path, theme:str) -> None:
    """
    Verify that when a project name and project version are provided, the
    generated HTML footer shows the project version.
    """
    system = model.System(model.Options.from_args([
        '--project-version', '1.2.3',
    ]))

    builder = system.systemBuilder(system)
    builder.addModule(testpackages / "allgames")
    builder.addModule(testpackages / "basic")
    builder.buildModules()

    w = writer.TemplateWriter(tmp_path, _template_lookup(theme))
    w.writeSummaryPages(system)

    assert '1.2.3' in (tmp_path / 'index.html').read_text(encoding='utf-8')

@theme_param
def test_project_version_is_None_not_in_footer(tmp_path: Path, theme:str) -> None:
    """
    Verify that when a project version is NOT provided, the
    generated HTML footer doesn't show 'None' as the version.
    """
    system = model.System(model.Options.from_args([]))

    builder = system.systemBuilder(system)
    builder.addModule(testpackages / "allgames")
    builder.addModule(testpackages / "basic")
    builder.buildModules()

    w = writer.TemplateWriter(tmp_path, _template_lookup(theme))
    w.writeSummaryPages(system)

    assert 'API Documentation</a> for my project,\n' in (
        tmp_path / 'index.html').read_text(encoding='utf-8')

@pytest.mark.parametrize('_order', ["alphabetical", "source"])
def test_objects_order_mixed_modules_and_packages(_order:str) -> None:
    """
    Packages and modules are mixed when sorting with objects_order.
    """
    system = model.System()

    top = fromText('', modname='top', is_package=True, system=system)
    fromText('', parent_name='top', modname='aaa', system=system)
    fromText('', parent_name='top', modname='bbb', system=system)
    fromText('', parent_name='top', modname='aba', system=system, is_package=True)
    
    _sorted = sorted(top.contents.values(), key=util.objects_order(_order)) # type:ignore
    names = [s.name for s in _sorted]

    assert names == ['aaa', 'aba', 'bbb']

def test_change_member_order() -> None:
    """
    Default behaviour is to sort everything by privacy, kind and then by name.
    But we allow to customize the class and modules members independendly, 
    the reason for this is to permit to match rustdoc behaviour, 
    that is to sort class members by source, the rest by name.
    """
    system = model.System()
    assert system.options.cls_member_order == system.options.mod_member_order == "alphabetical"
    
    mod = fromText('''\
    class Foo:
        def start():...
        def process_link():...
        def process_emphasis():...
        def process_blockquote():...
        def process_table():...
        def end():...
    
    class Bar:...

    b,a = 1,2
    ''', system=system)

    _sorted = sorted(mod.contents.values(), key=system.membersOrder(mod))
    assert [s.name for s in _sorted] == ['Bar', 'Foo', 'a', 'b'] # default ordering is alphabetical

    system.options.mod_member_order = 'source'
    _sorted = sorted(mod.contents.values(), key=system.membersOrder(mod))
    assert [s.name for s in _sorted] == ['Foo', 'Bar', 'b', 'a']
    
    Foo = mod.contents['Foo']

    _sorted = sorted(Foo.contents.values(), key=system.membersOrder(Foo))
    names = [s.name for s in _sorted]
    
    assert names ==['end',
                    'process_blockquote',
                    'process_emphasis',
                    'process_link',
                    'process_table',
                    'start',]

    system.options.cls_member_order = "source"
    _sorted = sorted(Foo.contents.values(), key=system.membersOrder(Foo))
    names = [s.name for s in _sorted]
    
    assert names == ['start', 
                     'process_link', 
                     'process_emphasis', 
                     'process_blockquote', 
                     'process_table', 
                     'end']

def test_ivar_field_order_precedence(capsys: CapSys) -> None:
    """
    We special case the linen umber coming from docstring fields such that they can get overriden
    by AST linenumber.
    """
    system = model.System(model.Options.from_args(['--cls-member-order=source']))
    mod = fromText('''
    import attr
    __docformat__ = 'restructuredtext'
    @attr.s
    class Foo:
        """
        :ivar a: `broken1 <>`_ Thing.
        :ivar b: `broken2 <>`_ Stuff.
        """

        b = attr.ib()
        a = attr.ib()
    ''', system=system)
    
    Foo = mod.contents['Foo']
    getHTMLOf(Foo, 'base')
    assert Foo.docstring_lineno == 7
    
    assert Foo.parsed_docstring.fields[0].lineno == 0 # type:ignore
    assert Foo.parsed_docstring.fields[1].lineno == 1 # type:ignore

    assert Foo.contents['a'].linenumber == 12
    assert Foo.contents['b'].linenumber == 11

    assert Foo.contents['a'].docstring_lineno == 7
    assert Foo.contents['b'].docstring_lineno == 8

    _sorted = sorted(Foo.contents.values(), key=system.membersOrder(Foo))
    names = [s.name for s in _sorted]
                     # auto-generated __init__
    assert names == ['__init__', 'b', 'a'] # should be 'b', 'a'.


src_crash_xml_entities = '''\
"""
These are non-breaking spaces
=============================

docstring.
"""

A: Literal['These are non-breaking spaces.'] = True

B = ({}, 'These are non-breaking spaces.')

V = True
"""
These are non-breaking spaces.
"""

@thing('These are non-breaking spaces.')
def g():
    ...

def h() -> Literal['These are non-breaking spaces.']:
    ...


def f(a:Literal['These are non-breaking spaces.']='These are non-breaking spaces.') -> int:
    return {}

def i():
    """
    Stuff

    @rtype: V of C
    """
    ...

class C(Literal['These are non-breaking spaces.']):
    ...

'''

@pytest.mark.parametrize('processtypes', [True, False])
def test_crash_xmlstring_entities(capsys:CapSys, processtypes:bool) -> None:
    """
    Crash test for https://github.com/twisted/pydoctor/issues/641
    
    This test might fail in the future, when twisted's XMLString supports XHTML entities (see https://github.com/twisted/twisted/issues/11581). 
    But it will always fail for python 3.6 since twisted dropped support for these versions of python.
    """
    system = model.System()
    system.options.verbosity = -1
    system.options.processtypes=processtypes
    mod = fromText(src_crash_xml_entities, system=system, modname='test')
    for o in mod.system.allobjects.values():
        epydoc2stan.ensure_parsed_docstring(o)
    getHTMLOf(mod, 'base')
    getHTMLOf(mod.contents['C'], 'base')

    warnings = '''\
test:2: bad docstring: SAXParseException: <unknown>.+ undefined entity
test:25: bad signature: SAXParseException: <unknown>.+ undefined entity
test:17: bad rendering of decorators: SAXParseException: <unknown>.+ undefined entity
test:21: bad signature: SAXParseException: <unknown>.+ undefined entity
test:30: bad docstring: SAXParseException: <unknown>.+ undefined entity
test:8: bad annotation: SAXParseException: <unknown>:.+ undefined entity
test:10: bad rendering of constant: SAXParseException: <unknown>.+ undefined entity
test:14: bad docstring: SAXParseException: <unknown>.+ undefined entity
test:36: bad rendering of class signature: SAXParseException: <unknown>.+ undefined entity'''.splitlines()
    
    actual = [a for a in capsys.readouterr().out.splitlines() if a]
    assert len(warnings) == len(actual)
    for a,e in zip(actual, warnings):
        assert re.match(e, a), (f'{a!r} doesn not match {e}')

@pytest.mark.parametrize('processtypes', [True, False])
def test_crash_xmlstring_entities_rst(capsys:CapSys, processtypes:bool) -> None:
    """Idem for RST"""
    system = model.System()
    system.options.verbosity = -1
    system.options.processtypes=processtypes
    system.options.docformat = 'restructuredtext'
    mod = fromText(src_crash_xml_entities.replace('@type', ':type').replace('@rtype', ':rtype').replace('==', "--"), modname='test', system=system)
    for o in mod.system.allobjects.values():
        epydoc2stan.ensure_parsed_docstring(o)
    getHTMLOf(mod, 'base')
    getHTMLOf(mod.contents['C'], 'base')

    warnings = '''\
test:2: bad docstring: SAXParseException: <unknown>.+ undefined entity
test:25: bad signature: SAXParseException: <unknown>.+ undefined entity
test:17: bad rendering of decorators: SAXParseException: <unknown>.+ undefined entity
test:21: bad signature: SAXParseException: <unknown>.+ undefined entity
test:30: bad docstring: SAXParseException: <unknown>.+ undefined entity
test:8: bad annotation: SAXParseException: <unknown>.+ undefined entity
test:10: bad rendering of constant: SAXParseException: <unknown>.+ undefined entity
test:14: bad docstring: SAXParseException: <unknown>.+ undefined entity
test:36: bad rendering of class signature: SAXParseException: <unknown>.+ undefined entity'''.splitlines()

    actual = [a for a in capsys.readouterr().out.splitlines() if a]
    assert len(warnings) == len(actual)
    for a,e in zip(actual, warnings):
        assert re.match(e, a), (f'{a!r} doesn not match {e}')

@theme_param
def test_constructor_renders(capsys:CapSys, theme: str) -> None:
    src = '''\
    class Animal(object):
        # pydoctor can infer the constructor to be: "Animal(name)"
        def __new__(cls, name):
            ...
    '''

    mod = fromText(src)
    html = getHTMLOf(mod.contents['Animal'], theme)
    assert 'Constructor: ' in html
    assert 'Animal(name)' in html

@theme_param
def test_typealias_string_form_linked(theme: str) -> None:
    """
    The type aliases should be unstring before beeing presented to reader, such that
    all elements can be linked. 
    
    Test for issue https://github.com/twisted/pydoctor/issues/704
    """
    
    mod = fromText('''
    from typing import Callable
    ParserFunction = Callable[[str, List['ParseError']], 'ParsedDocstring']
    class ParseError:
        ...
    class ParsedDocstring:
        ...
    ''', modname='pydoctor.epydoc.markup')

    typealias = mod.contents['ParserFunction']
    assert isinstance(typealias, model.Attribute)
    html = getHTMLOfAttribute(typealias, theme)
    assert 'href="pydoctor.epydoc.markup.ParseError.html"' in html
    assert 'href="pydoctor.epydoc.markup.ParsedDocstring.html"' in html

@theme_param
def test_class_hierarchy_links_top_level_names(theme: str) -> None:
    system = model.System()
    system.intersphinx = InMemoryInventory() # type:ignore
    src = '''\
    from socket import socket
    class Stuff(socket):
        ...
    '''
    mod = fromText(src, system=system)
    index = flatten(ClassIndexPage(mod.system, _template_lookup(theme)))
    assert 'href="https://docs.python.org/3/library/socket.html#socket.socket"' in index

@theme_param
def test_canonical_links(theme: str) -> None:
    src = '''
    var = True
    class Cls:
        foo = False
    '''
    mod = fromText(src, modname='t', system=model.System(model.Options.from_args(
        ['--html-base-url=https://example.org/t/docs']
    )))
    html1 = getHTMLOf(mod, theme)
    html2 = getHTMLOf(mod.contents['Cls'], theme)

    assert '<link rel="canonical" href="https://example.org/t/docs/index.html"' in html1
    assert '<link rel="canonical" href="https://example.org/t/docs/t.Cls.html"' in html2

@theme_param
def test_canonical_links_two_root_modules(theme: str) -> None:
    src = '''
    var = True
    class Cls:
        foo = False
    '''
    mod = fromText(src, modname='t', system=model.System(model.Options.from_args(
        ['--html-base-url=https://example.org/t/docs']
    )))
    mod2 = fromText(src, modname='t2', system=mod.system)
    html1 = getHTMLOf(mod, theme)
    html2 = getHTMLOf(mod.contents['Cls'], theme)

    assert '<link rel="canonical" href="https://example.org/t/docs/t.html"' in html1
    assert '<link rel="canonical" href="https://example.org/t/docs/t.Cls.html"' in html2

    html3 = getHTMLOf(mod2, theme)
    html4 = getHTMLOf(mod2.contents['Cls'], theme)

    assert '<link rel="canonical" href="https://example.org/t/docs/t2.html"' in html3
    assert '<link rel="canonical" href="https://example.org/t/docs/t2.Cls.html"' in html4

def test_namespace_package_doesnt_show_as_undocumented() -> None:
    systemcls = lambda: model.System(model.Options.from_args(
        ['--html-viewsource-base=https://github.com/some/repo/tree/master',
         f'--project-base-dir={testpackages / "namespaces"}']))

    system = processPackage(['namespaces/project1/lvl1', 
                             'namespaces/project2/lvl1'], systemcls)

    assert isinstance(root:=system.allobjects['lvl1'], model.Package)
    assert root.kind is model.DocumentableKind.NAMESPACE_PACKAGE

    assert isinstance(nested:=root.contents['lvl2'], model.Package)
    assert nested.kind is model.DocumentableKind.NAMESPACE_PACKAGE

    html1 = getHTMLOf(root, 'base')

    assert 'Undocumented' not in html1
    assert 'Contains 1 known namespace package.' in html1

    html2 = getHTMLOf(nested, 'base')
    assert 'Contains 2 known packages.' in html2

@theme_param
def test_namespace_package_source_links(theme: str) -> None:
    systemcls = lambda: model.System(model.Options.from_args(
        ['--html-viewsource-base=https://github.com/some/repo/tree/master',
         f'--project-base-dir={testpackages / "namespaces"}']))

    system = processPackage(['namespaces/project1/lvl1', 
                             'namespaces/project2/lvl1'], systemcls)

    assert isinstance(root:=system.allobjects['lvl1'], model.Package)
    assert root.kind is model.DocumentableKind.NAMESPACE_PACKAGE

    assert isinstance(nested:=root.contents['lvl2'], model.Package)
    assert nested.kind is model.DocumentableKind.NAMESPACE_PACKAGE

    html1 = getHTMLOf(root, theme)
    html2 = getHTMLOf(nested, theme)

    assert ('<a href="https://github.com/some/repo/tree/master/project1/lvl1" class="sourceLink">(source)</a>, '
        '<a href="https://github.com/some/repo/tree/master/project2/lvl1" class="sourceLink">(source)</a>') in html1
    
    assert ('<a href="https://github.com/some/repo/tree/master/project1/lvl1/lvl2" class="sourceLink">(source)</a>, '
        '<a href="https://github.com/some/repo/tree/master/project2/lvl1/lvl2" class="sourceLink">(source)</a>') in html2

@theme_param
def test_regular_package_source_links(theme: str) -> None:
    systemcls = lambda: model.System(model.Options.from_args(
        ['--html-viewsource-base=https://github.com/some/repo/tree/master',
         f'--project-base-dir={testpackages}']))
    
    system = processPackage('basic', systemcls)
    assert isinstance(root:=system.allobjects['basic'], model.Package)
    assert root.kind is model.DocumentableKind.PACKAGE
    assert root.source_href == 'https://github.com/some/repo/tree/master/basic/__init__.py'
    assert root.source_hrefs == ['https://github.com/some/repo/tree/master/basic/__init__.py']
    html1 = getHTMLOf(root, theme)
    assert (f'<a href="{root.source_href}" class="sourceLink">(source)</a>') in html1


# Cases for pep-0695
@pytest.mark.skipif(sys.version_info < (3,12), reason='Usage of type variables')
@systemcls_param
def test_pep_695_generic_classes(systemcls: Type[model.System]) -> None:
    src = '''
    # The following generates no compiler error, but a type checker
    # should generate an error because an upper bound type must be concrete,
    # and ``Sequence[S]`` is generic. Future extensions to the type system may
    # eliminate this limitation.
    class ClassA[S, T: Sequence[S]]: ...

    # The following generates no compiler error, because the bound for ``S``
    # is lazily evaluated. However, type checkers should generate an error.
    # But pydoctor is not a checker
    class ClassB[S: Sequence[T], T]: ...
    '''
    mod = fromText(src, systemcls=systemcls, modname='t')
    assert ('[<span class="rst-type-param">S</span>, '
            '<span class="rst-type-param">T</span>: '
            'Sequence[<wbr></wbr>S]]') in flatten(
                pages.format_class_signature(mod.contents['ClassA'])) # type:ignore
    
    assert ('[<span class="rst-type-param">S</span>: '
            'Sequence[<wbr></wbr>T], '
            '<span class="rst-type-param">T</span>]') in flatten(
                pages.format_class_signature(mod.contents['ClassB'])) # type:ignore

@pytest.mark.skipif(sys.version_info < (3,12), reason='Usage of type variables')
@systemcls_param
def test_pep_695_generic_classes_and_methods(systemcls: Type[model.System]) -> None:
    src = '''
    class ClassA[T](Sequence[T]):
        T = 1
                                         # That's a type checker error, but pydoctor is not a checker.
        def method3[T](self, x: T = T):  # Parameter 'x' has type T (scoped to method3)
                                         # default value is 1, unfortunately no links to type variables 
                                         # are generated so everything is linked to the class variable T at this point.
            ...
    '''

    mod = fromText(src, systemcls=systemcls, modname='t')
    meth = mod.contents['ClassA'].contents['method3']
    assert isinstance(meth, model.Function)
    html = flatten(pages.format_function_def('method3', False, meth))

    # The following is a bit unfortunate, because the type 
    # of parameter 'x' is linked to the class variable T, 
    # not to the type variable T scoped to method3.
    assert ('<span class="py-keyword">def</span>&#160;<span class="py-defname">'
            'method3</span><span class="function-signature">'
            '[<span class="rst-type-param">T</span>]'
            '(<span class="rst-sig-param"><span class="rst-undocumented">'
            'self</span>, </span><span class="rst-sig-param">x: <code>'
            '<a href="#T" class="internal-link" title="t.ClassA.T">'
            'T</a></code> = <a href="#T" class="internal-link" title="t.ClassA.T">'
            'T</a></span>)</span>:') in html

@pytest.mark.skipif(sys.version_info < (3,12), reason='Usage of type variables')
@systemcls_param
def test_pep_695_generic_functions(systemcls: Type[model.System]) -> None:
    src = '''
    def func1[T](a: T) -> T: ...  # OK

    V = bool(T)  # Runtime error: 'T' is not defined

    def func2[T](a = list[T]): ...  # Runtime error: 'T' is not defined

    @dec(list[T])  # Runtime error: 'T' is not defined
    def func3[T](): ...
    '''
    mod = fromText(src, systemcls=systemcls, modname='t')
    f1, f2, f3 = (mod.contents['func1'], 
                  mod.contents['func2'], 
                  mod.contents['func3'])
    v1 = mod.contents['V']

    htmlv1 = flatten(epydoc2stan.format_attribute_value(v1)) # type:ignore
    assert '<a href=' not in htmlv1

    html1 = flatten(pages.format_function_def('func1', False, f1)) # type:ignore
    assert ('<span class="py-keyword">def</span>&#160;<span class="py-defname">'
            'func1</span><span class="function-signature">['
            '<span class="rst-type-param">T</span>]('
            '<span class="rst-sig-param">a: <code>T</code></span>)'
            ' -&gt; <code>T</code></span>:') in html1

    html2 = flatten(pages.format_signature(f2)) # type:ignore
    assert '<a href=' not in html2

    html3 = flatten(pages.format_decorators(f3)) # type:ignore
    assert '<a href=' not in html3

@pytest.mark.skipif(sys.version_info < (3,12), reason='Usage of type variables')
@systemcls_param
def test_pep_695_nested_generics(systemcls: Type[model.System]) -> None:
    src = '''
    class Outer:
        class Private:
            pass

        # If the type parameter scope was like a traditional scope,
        # the base class 'Private' would not be accessible here.
        class Inner[T:Private]:
            pass

        # Likewise, 'Inner' would not be available in these type annotations.
        def method1[T](self, a: Inner[T]) -> Inner[T]:
            return a
    '''
    mod = fromText(src, systemcls=systemcls, modname='t')
    
    inner = mod.contents['Outer'].contents['Inner']
    assert isinstance(inner, model.Class)
    assert ('[<span class="rst-type-param">T</span>: <a href="t.Outer.Private.html" '
            'class="internal-link" title="t.Outer.Private">Private</a>]'
            ) in flatten(pages.format_class_signature(inner))

    meth = mod.contents['Outer'].contents['method1']
    assert isinstance(meth, model.Function)
    assert ('<span class="py-keyword">def</span>&#160;<span class="py-defname">method1</span>'
            '<span class="function-signature">[<span class="rst-type-param">T</span>]'
            '(<span class="rst-sig-param"><span class="rst-undocumented">self</span>, </span>'
            '<span class="rst-sig-param">a: <code><a href="t.Outer.Inner.html" class="internal-link" title="t.Outer.Inner">'
            'Inner</a>[<wbr></wbr>T]</code></span>) -&gt; <code><a href="t.Outer.Inner.html" class="internal-link" title="t.Outer.Inner">'
            'Inner</a>[<wbr></wbr>T]</code></span>:'
            ) in flatten(pages.format_function_def(meth.name, meth.is_async, meth))

@pytest.mark.skipif(sys.version_info < (3,12), reason='Usage of type variables')
@systemcls_param
def test_pep_695_nested_generics_name_collision(systemcls: Type[model.System]) -> None:
    # This example is taken straight from the PEP.
    src = '''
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

    '''
    mod = fromText(src, systemcls=systemcls, modname='t')
    
    T_1 = mod.contents['Outer'].contents['T_1']
    assert isinstance(T_1, model.Attribute)
    assert ('<pre class="attribute-value"><code>bool[<wbr></wbr>'
            '<a href="#T" class="internal-link" title="t.Outer.T">T</a>]</code></pre>') in flatten(epydoc2stan.format_attribute_value(T_1))

    T_2 = mod.contents['Outer'].contents['Inner'].contents['T_2']
    assert isinstance(T_2, model.Attribute)
    assert ('<pre class="attribute-value"><code>bool[<wbr></wbr>'
            '<a href="#T" class="internal-link" title="t.Outer.Inner.T">T</a>]</code></pre>') in flatten(epydoc2stan.format_attribute_value(T_2))

    T_3 = mod.contents['Outer'].contents['Inner'].contents['T_3']
    assert isinstance(T_3, model.Attribute)
    # The following is a bit unfortunate
    assert ('<code><a href="index.html#T" class="internal-link" title="t.T">T</a></code>'
            ) in flatten(epydoc2stan.type2stan(T_3) or '')

    T_4 = mod.contents['Outer'].contents['Inner'].contents['T_4']
    assert isinstance(T_4, model.Attribute)
    assert ('<code>V</code>') in flatten(epydoc2stan.type2stan(T_4) or '')