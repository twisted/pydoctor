"""
Parser for google-style docstrings. 

@See: L{pydoctor.epydoc.markup.numpy}
@See: L{pydoctor.epydoc.markup._napoleon}
"""
from __future__ import annotations

from pydoctor.epydoc.markup import ObjClass, ParserFunction
from pydoctor.epydoc.markup._napoleon import NapoelonDocstringParser


def get_parser(objclass: ObjClass | None, *,
               enable_unsecure_directives: bool = False) -> ParserFunction:
    """
    Returns the parser function. Behaviour will depend on the documentable type and system options.
    """
    return NapoelonDocstringParser(
        objclass, enable_unsecure_directives=enable_unsecure_directives
        ).parse_google_docstring
