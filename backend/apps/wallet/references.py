"""Treat the same transfer reference as one, however a person typed it."""

import unicodedata

ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def clean_reference(value):
    """Drop spaces and invisible direction marks, and write Arabic digits as 0-9."""
    kept = (
        character
        for character in value.translate(ARABIC_DIGITS)
        if not character.isspace() and unicodedata.category(character) != "Cf"
    )
    return "".join(kept)


def same_reference(first, second):
    return clean_reference(first).upper() == clean_reference(second).upper()
