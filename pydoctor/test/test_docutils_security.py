"""
Tests for disabling insecure docutils features by default.
"""
from __future__ import annotations

from pathlib import Path
from textwrap import dedent
from typing import List

import docutils.io
import pytest

from pydoctor import epydoc2stan, model
from pydoctor.epydoc.markup import ParseError, get_parser_by_name
from pydoctor.options import Options
from pydoctor.stanutils import flatten
from pydoctor.test import NotFoundLinker
from pydoctor.test.test_astbuilder import fromText

RAW_SCRIPT = '<script>alert("pwned")</script>'

RAW_DOCSTRING = f"""
Intro paragraph.

.. raw:: html

   {RAW_SCRIPT}
"""


def _parse(
        docformat: str, docstring: str, *,
        enable_unsecure_directives: bool = False,
        ) -> tuple[str, List[ParseError]]:
    """
    Parse a docstring and render it to HTML for the given docformat.
    """
    errors: List[ParseError] = []
    parser = get_parser_by_name(
        docformat, enable_unsecure_directives=enable_unsecure_directives)
    parsed = parser(docstring, errors)
    return flatten(parsed.to_stan(NotFoundLinker())), errors


def _fail_if_file_read(*args: object, **kwargs: object) -> None:
    """
    Replacement for L{docutils.io.FileInput} that fails if a file is read.
    """
    raise AssertionError("docutils attempted to read an external file")


def test_enable_unsecure_directives_cli_option() -> None:
    """
    The new option is off by default and can be enabled on the command line.
    """
    assert Options.defaults().enable_unsecure_directives is False
    assert Options.from_args(
        ["--enable-unsecure-directives"]).enable_unsecure_directives is True


@pytest.mark.parametrize(("filename", "config"), [
    ("pydoctor.ini", "[pydoctor]\nenable-unsecure-directives = true\n"),
    ("pyproject.toml", "[tool.pydoctor]\nenable-unsecure-directives = true\n"),
    ])
def test_enable_unsecure_directives_config_option(
        tmp_path: Path, filename: str, config: str) -> None:
    """
    The new option can also be enabled from a configuration file.
    """
    conf_file = tmp_path / filename
    conf_file.write_text(config, encoding="utf-8")
    options = Options.from_args([f"--config={conf_file}"])
    assert options.enable_unsecure_directives is True


def test_raw_disabled_by_default() -> None:
    """
    The raw directive does not emit its content unless explicitly enabled.
    """
    html, errors = _parse("restructuredtext", RAW_DOCSTRING)
    assert RAW_SCRIPT not in html
    assert "<script>" not in html
    assert any(
        "raw" in error.descr() and "disabled" in error.descr()
        for error in errors)


def test_include_disabled_by_default(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    The include directive is disabled and does not read external files.
    """
    secret = tmp_path / "secret.txt"
    secret.write_text("INCLUDED-SECRET-CONTENT", encoding="utf-8")
    monkeypatch.setattr(docutils.io, "FileInput", _fail_if_file_read)

    html, errors = _parse(
        "restructuredtext", f".. include:: {secret.as_posix()}\n")

    assert "INCLUDED-SECRET-CONTENT" not in html
    assert any(
        "include" in error.descr() and "disabled" in error.descr()
        for error in errors)


def test_raw_file_disabled_by_default(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    The raw directive does not read files through its :file: option.
    """
    secret = tmp_path / "secret.html"
    secret.write_text("<b>RAW-FILE-SECRET</b>", encoding="utf-8")
    monkeypatch.setattr(docutils.io, "FileInput", _fail_if_file_read)
    docstring = f".. raw:: html\n   :file: {secret.as_posix()}\n"

    html, errors = _parse("restructuredtext", docstring)

    assert "RAW-FILE-SECRET" not in html
    assert any(
        "raw" in error.descr() and "disabled" in error.descr()
        for error in errors)


@pytest.mark.parametrize("docformat", ["restructuredtext", "google", "numpy"])
def test_raw_enabled_by_opt_in(docformat: str) -> None:
    """
    The raw directive works again when it is explicitly enabled, for all
    reStructuredText-based docformats.
    """
    html, errors = _parse(
        docformat, dedent(RAW_DOCSTRING), enable_unsecure_directives=True)
    assert RAW_SCRIPT in html
    assert not errors


def test_include_enabled_by_opt_in(tmp_path: Path) -> None:
    """
    The include directive works again when it is explicitly enabled.
    """
    source = tmp_path / "included.txt"
    source.write_text("INCLUDED-CONTENT-42", encoding="utf-8")
    docstring = f".. include:: {source.as_posix()}\n"

    html, errors = _parse(
        "restructuredtext", docstring, enable_unsecure_directives=True)

    assert "INCLUDED-CONTENT-42" in html
    assert not errors


def test_docutils_config_file_cannot_enable_directives(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    A docutils configuration file cannot override the secure defaults.
    """
    secret = tmp_path / "secret.txt"
    secret.write_text("INCLUDED-SECRET-CONTENT", encoding="utf-8")
    conf_file = tmp_path / "docutils.conf"
    conf_file.write_text(
        "[parsers]\nraw_enabled: true\nfile_insertion_enabled: true\n",
        encoding="utf-8")
    monkeypatch.setenv("DOCUTILSCONFIG", str(conf_file))
    monkeypatch.setattr(docutils.io, "FileInput", _fail_if_file_read)
    docstring = RAW_DOCSTRING + f"\n.. include:: {secret.as_posix()}\n"

    html, errors = _parse("restructuredtext", docstring)

    assert RAW_SCRIPT not in html
    assert "INCLUDED-SECRET-CONTENT" not in html
    assert errors


def test_safe_directives_still_work() -> None:
    """
    Regular directives keep working with the secure defaults.
    """
    docstring = """
.. note::

   A regular note.

.. code:: python

   value = 1
"""
    html, errors = _parse("restructuredtext", docstring)
    assert "A regular note." in html
    assert "value = 1" in html
    assert not errors


def test_system_blocks_raw_by_default() -> None:
    """
    Docstrings parsed by a default system do not emit raw HTML.
    """
    system = model.System(model.Options.from_args(
        ["-q", "--docformat=restructuredtext"]))
    module = fromText(f'"""\n{RAW_DOCSTRING}\n"""\n', system=system)

    html = flatten(epydoc2stan.format_docstring(module))

    assert RAW_SCRIPT not in html
    assert "<script>" not in html
    assert module.fullName() in system.parse_errors["docstring"]


def test_system_enables_raw_with_option() -> None:
    """
    The CLI option is forwarded from the system options to the parser.
    """
    system = model.System(model.Options.from_args([
        "-q", "--docformat=restructuredtext", "--enable-unsecure-directives"]))
    module = fromText(f'"""\n{RAW_DOCSTRING}\n"""\n', system=system)

    html = flatten(epydoc2stan.format_docstring(module))

    assert RAW_SCRIPT in html
    assert not system.parse_errors["docstring"]
