"""Format signatures, keeping track of what each name in them refers to."""

import re
from collections.abc import Collection, Iterable
from typing import NamedTuple

import griffe
from griffe import ParameterKind

LINE_LENGTH = 84
LONGEST_VALUE = 400


class Token(NamedTuple):
    text: str
    path: str = ""
    """The dotted path of the object that the text names, if it is a name."""


Code = list[Token]


def literal(text: str) -> Code:
    return [Token(text)]


def plain(code: Code) -> str:
    return "".join(token.text for token in code)


def join(separator: str, parts: Iterable[Code]) -> Code:
    return [token for part in parts for token in literal(separator) + part][1:]


def expression(value: griffe.Expr | str | None) -> Code:
    match value:
        case None:
            return []
        case str():
            return literal(re.sub(r"""^'([^'"]*)'$""", r'"\1"', value))
        case griffe.ExprName():
            return [Token(value.name, value.canonical_path)]
        case griffe.ExprSubscript(left=griffe.ExprName(name="Annotated"), slice=griffe.ExprTuple(elements=elements)):
            return expression(elements[0])
        case griffe.ExprCall(function=griffe.ExprLambda(body=body)):
            return expression(body)
        case _:
            return [token for part in value.iterate(flat=True) for token in expression(part)]


def field_arguments(attribute: griffe.Attribute) -> dict[str, griffe.Expr | str]:
    """The arguments of an attribute's `Field(...)` or `field(...)`. Any other value counts as `default`."""
    metadata: list[griffe.Expr | str] = []
    if isinstance(attribute.annotation, griffe.ExprSubscript):
        if isinstance(attribute.annotation.slice, griffe.ExprTuple):
            metadata += attribute.annotation.slice.elements

    arguments: dict[str, griffe.Expr | str] = {}
    for value in [*metadata, attribute.value]:
        if isinstance(value, griffe.ExprCall) and value.canonical_name in ("Field", "field"):
            for argument in value.arguments:
                if isinstance(argument, griffe.ExprKeyword):
                    arguments[argument.name] = argument.value
                else:
                    arguments["default"] = argument
        elif value is attribute.value and value is not None:
            arguments["default"] = value
    return arguments


def default_of(attribute: griffe.Attribute) -> griffe.Expr | str | None:
    arguments = field_arguments(attribute)
    if "default_factory" in arguments:
        factory = arguments["default_factory"]
        return griffe.ExprCall(factory, []) if isinstance(factory, griffe.Expr) else factory
    return None if arguments.get("default") == "..." else arguments.get("default")


def _declaration(name: str, annotation: griffe.Expr | str | None, value: Code) -> Code:
    target = join(": ", filter(None, [literal(name), expression(annotation)]))
    return join(" = ", filter(None, [target, value]))


def _parameters(parameters: Iterable[griffe.Parameter], unlisted: Collection[str]) -> list[Code]:
    """One item per parameter and separator, with `...` in place of the unlisted parameters."""
    by_kind: dict[ParameterKind | None, list[Code]] = {kind: [] for kind in ParameterKind}
    ellipsis = literal("...")
    for parameter in parameters:
        items = by_kind[parameter.kind]
        if parameter.name in unlisted:
            # The order of keyword-only parameters doesn't matter, so they share one `...` at the end.
            items = by_kind[ParameterKind.var_keyword] if parameter.kind is ParameterKind.keyword_only else items
            if items[-1:] != [ellipsis]:
                items.append(ellipsis)
        elif parameter.kind is ParameterKind.var_positional:
            items.append(_declaration(f"*{parameter.name}", parameter.annotation, []))
        elif parameter.kind is ParameterKind.var_keyword:
            items.append(_declaration(f"**{parameter.name}", parameter.annotation, []))
        else:
            items.append(_declaration(parameter.name, parameter.annotation, expression(parameter.default)))

    if by_kind[ParameterKind.positional_only]:
        by_kind[ParameterKind.positional_only].append(literal("/"))
    if by_kind[ParameterKind.keyword_only] and not by_kind[ParameterKind.var_positional]:
        by_kind[ParameterKind.keyword_only].insert(0, literal("*"))
    return [item for items in by_kind.values() for item in items]


def _call(head: str, items: list[Code], tail: Code) -> Code:
    one_line = literal(f"{head}(") + join(", ", items) + literal(")") + tail
    if not items or len(plain(one_line)) <= LINE_LENGTH:
        return one_line
    return literal(f"{head}(\n    ") + join(",\n    ", items) + literal(",\n)") + tail


def public_parameters(function: griffe.Function) -> list[griffe.Parameter]:
    return [
        parameter
        for parameter in function.parameters
        if parameter.name not in ("self", "cls") and (parameter.required or not parameter.name.startswith("_"))
    ]


def function_signature(function: griffe.Function) -> Code:
    keyword = "async def" if "async" in function.labels else "def"
    returns = literal(" -> ") + expression(function.returns) if function.returns else []
    return _call(f"{keyword} {function.name}", _parameters(public_parameters(function), ()), returns)


def class_signature(name: str, parameters: list[griffe.Parameter], unlisted: Collection[str]) -> Code:
    return _call(f"class {name}", _parameters(parameters, unlisted), []) if parameters else literal(f"class {name}")


def attribute_signature(attribute: griffe.Attribute) -> Code:
    has_value = attribute.labels & {"module-attribute", "class-attribute"}
    value = expression(default_of(attribute)) if has_value else []
    one_line = plain(_declaration(attribute.name, attribute.annotation, value))
    is_union = isinstance(attribute.value, griffe.ExprBinOp) and " | " in plain(value) and "[" not in plain(value)
    if is_union and len(one_line) > LINE_LENGTH:
        members = [Token(text.replace(" | ", "\n    | "), path) for text, path in value]
        value = literal("(\n    ") + members + literal("\n)")
    elif len(plain(value)) > LONGEST_VALUE:
        value = literal("...")
    return _declaration(attribute.name, attribute.annotation, value)
