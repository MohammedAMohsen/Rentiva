import re
import unicodedata
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import ProhibitNullCharactersValidator
from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError
from rest_framework.validators import ProhibitSurrogateCharactersValidator

from .models import SpecDefinition


def search_key(value):
    text = unicodedata.normalize("NFKD", value).casefold()
    characters = [
        str(unicodedata.decimal(character, character))
        for character in text
        if not unicodedata.category(character).startswith("M") and character != "ـ"
    ]
    return " ".join("".join(characters).split())


def specification_value(definition, value):
    kind = definition.kind
    if kind == SpecDefinition.Kind.TEXT and isinstance(value, str) and search_key(value):
        if len(value) <= 150:
            try:
                ProhibitNullCharactersValidator()(value)
                ProhibitSurrogateCharactersValidator()(value)
            except (DjangoValidationError, ValidationError):
                raise ValidationError({"specifications": "Invalid specification text."}) from None
            return value
    if kind == SpecDefinition.Kind.BOOLEAN and type(value) is bool:
        return value
    if kind == SpecDefinition.Kind.INTEGER and type(value) is int and abs(value) <= 2**53 - 1:
        return value
    if kind == SpecDefinition.Kind.ENUM and value in definition.enum_values:
        return value
    if kind == SpecDefinition.Kind.DECIMAL and type(value) in (str, int):
        canonical = decimal_key(search_key(str(value)))
        if canonical is not None:
            return canonical
    raise ValidationError(
        {"specifications": _("Invalid value for {key}.").format(key=definition.key)}
    )


def decimal_key(value):
    if re.fullmatch(r"-?[0-9]{1,12}(?:\.[0-9]{1,6})?", value):
        number = Decimal(value)
        return format(number.normalize(), "f") if number else "0"
    return None


def integer_key(value):
    if re.fullmatch(r"-?[0-9]{1,16}", value):
        return str(int(value))
    return None


def specification_key(value):
    return search_key(str(value))
