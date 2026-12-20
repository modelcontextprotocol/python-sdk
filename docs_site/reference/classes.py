"""Decide which fields and constructor parameters of a class are listed.

Listing a field or parameter makes it public API, so by default only the ones that a docstring describes are listed.
All of them are listed if `docs/site.yml` names the class, the `__all__` of a top-level package has the class, or its
`__init__` has a docstring.
"""

from dataclasses import dataclass

import griffe

from docs_site.reference import docstrings
from docs_site.reference.signatures import Code, class_signature, default_of, field_arguments, public_parameters


@dataclass(frozen=True)
class ClassInterface:
    fields: list[griffe.Attribute]
    has_unlisted_fields: bool
    init: griffe.Function | None
    """The `__init__` method, if the page has a Constructor section."""
    signature: Code


def base_names(cls: griffe.Class) -> set[str]:
    """The names of all base classes, including those from other packages."""
    bases = (base for ancestor in [cls, *cls.mro()] for base in ancestor.bases)
    return {base.canonical_name for base in bases if isinstance(base, griffe.Expr)}


def has_args_section(cls: griffe.Class) -> bool:
    return any(isinstance(section, griffe.DocstringSectionParameters) for section in docstrings.sections(cls))


def _init(cls: griffe.Class) -> griffe.Function | None:
    inits = (ancestor.members.get("__init__") for ancestor in [cls, *cls.mro()])
    return next((init for init in inits if isinstance(init, griffe.Function)), None)


def _fields(cls: griffe.Class) -> list[griffe.Attribute]:
    """The fields of a dataclass, Pydantic model, TypedDict or NamedTuple, including inherited ones."""
    declares_fields = "dataclass" in cls.labels or base_names(cls) & {"BaseModel", "TypedDict", "NamedTuple"}
    # The `__init__` that griffe generates for a dataclass has no line number.
    has_own_init = (init := _init(cls)) is not None and bool(init.lineno)
    if has_own_init or not declares_fields:
        return []
    members = {name: member for ancestor in reversed([cls, *cls.mro()]) for name, member in ancestor.members.items()}
    return [
        member
        for name, member in members.items()
        if isinstance(member, griffe.Attribute)
        and "instance-attribute" in member.labels
        and member.annotation is not None
        and not name.startswith("_")
        and field_arguments(member).get("init") != "False"
    ]


def _as_parameter(field: griffe.Attribute) -> griffe.Parameter:
    kind = griffe.ParameterKind.keyword_only
    return griffe.Parameter(field.name, annotation=field.annotation, kind=kind, default=default_of(field))


def class_interface(
    cls: griffe.Class, *, public_constructor: bool, public_fields: bool, hide_constructor: bool
) -> ClassInterface:
    init, fields = _init(cls), _fields(cls)
    if init is not None:
        parameters = public_parameters(init)
    else:
        parameters = [_as_parameter(field) for field in fields] if "BaseModel" in base_names(cls) else []

    public_constructor = public_constructor or (init is not None and init.has_docstring)
    listed = {parameter.name for parameter in parameters if public_constructor}
    listed.update(field.name for field in fields if public_constructor or public_fields or field.has_docstring)
    listed.update(docstrings.descriptions(cls))

    # Documenting the fields of an object that the SDK creates doesn't make its constructor public.
    if hide_constructor or not (public_constructor or has_args_section(cls)):
        init, parameters = None, []
    unlisted = {parameter.name for parameter in parameters} - listed
    has_content = init is not None and (init.has_docstring or len(parameters) > len(unlisted))
    return ClassInterface(
        fields=[field for field in fields if field.name in listed],
        has_unlisted_fields=any(field.name not in listed for field in fields),
        init=init if has_content else None,
        signature=class_signature(cls.name, parameters, unlisted),
    )
