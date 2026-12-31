from typing import List

from pydoctor.epydoc.markup import ParseError
from pydoctor.epydoc.markup.restructuredtext import parse_docstring
from pydoctor.linker import NotFoundLinker
from pydoctor.sphinx import SphinxInventory
from pydoctor.stanutils import flatten
from pydoctor.test import CapSys
from pydoctor.test.test_astbuilder import fromText
from pydoctor.test.test_epydoc2stan import docstring2html


def _rst2html(text: str) -> str:
    errors: List[ParseError] = []
    parsed = parse_docstring(text, errors)
    assert not errors
    return flatten(parsed.to_stan(NotFoundLinker()))


def test_sphinx_xref_tilde_prefix(capsys: CapSys) -> None:
    """
    A Sphinx ``~`` prefix shows only the last component of the target.
    """
    mod = fromText('''
    __docformat__ = 'restructuredtext'

    class Builder:
        def write_doc(self):
            """See `~.Builder.write_doc`, :py:meth:`~.Builder.write_doc` and `.Builder.write_doc`."""

    def top():
        """
        See `~builder.Builder.write_doc`, `~.Builder.write_doc()`
        and `custom name <~.Builder.write_doc>`.
        """
    ''', modname='builder')

    html = docstring2html(mod.contents['Builder'].contents['write_doc'])
    expected_link = '<a href="#write_doc" class="internal-link" title="builder.Builder.write_doc">write_doc</a>'
    assert html.count(expected_link) == 2
    assert 'title="builder.Builder.write_doc">Builder.write_doc</a>' in html
    assert '~' not in html

    html = docstring2html(mod.contents['top'])
    expected_url = 'href="builder.Builder.html#write_doc"'
    assert f'<a {expected_url} class="internal-link" title="builder.Builder.write_doc">write_doc</a>' in html
    assert f'<a {expected_url} class="internal-link" title="builder.Builder.write_doc">write_doc()</a>' in html
    assert f'<a {expected_url} class="internal-link" title="builder.Builder.write_doc">custom name</a>' in html
    assert not capsys.readouterr().out


def test_sphinx_xref_relative_prefix_prefers_current_namespace(capsys: CapSys) -> None:
    """
    A Sphinx relative target (leading dot) resolves in the current namespace
    before a global target with the same name.
    """
    mod = fromText('''
    __docformat__ = 'restructuredtext'

    def open():
        """See `.open` and `open`."""
    ''', modname='codecs')

    inventory = SphinxInventory(mod.system.msg)
    inventory._links['open'] = ('https://docs.python.org/3/library/functions.html', 'open')
    mod.system.intersphinx = inventory

    html = docstring2html(mod.contents['open'])
    assert 'title="codecs.open">open</a>' in html
    assert 'class="intersphinx-link"' in html
    assert html.index('title="codecs.open"') < html.index('docs.python.org')
    assert not capsys.readouterr().out


def test_sphinx_xref_suppressed_link(capsys: CapSys) -> None:
    """
    A Sphinx ``!`` prefix renders the reference as text without a link and
    without a warning for a missing target.
    """
    mod = fromText('''
    __docformat__ = 'restructuredtext'

    class C:
        """See `!missing`, :py:class:`!missing` and `!custom name <missing>`."""
    ''', modname='mod')

    html = docstring2html(mod.contents['C'])
    assert html.count('<code>missing</code>') == 2
    assert '<code>custom name</code>' in html
    assert '<a' not in html
    assert not capsys.readouterr().out


def test_rst_xref_sphinx_target_prefixes_render() -> None:
    """
    The Sphinx target prefixes also work with the markup layer alone.
    """
    assert _rst2html("`~.Builder.write_doc`") == '<code><a>write_doc</a></code>'
    assert _rst2html("`!Builder.write_doc`") == '<code>Builder.write_doc</code>'
