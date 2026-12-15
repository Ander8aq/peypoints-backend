"""Validadores estrictos de teléfonos mexicanos, montos, reglas y textos seguros."""

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

MEXICAN_2_DIGIT_NIRS: frozenset[str] = frozenset({"33", "55", "56", "81"})

_MEXICAN_3_DIGIT_RANGES: tuple[tuple[int, int], ...] = (
    (220, 297),
    (311, 395),
    (411, 499),
    (612, 698),
    (711, 797),
    (821, 899),
    (913, 999),
)

_EXCLUDED_3_DIGIT_NIRS: frozenset[str] = frozenset(
    {"200", "300", "400", "500", "555", "600", "700", "800", "900"}
)

_DEGENERATE_SEQUENCES: frozenset[str] = frozenset(
    {"0123456789", "1234567890", "0987654321", "9876543210"}
)


def _is_valid_mexican_nir(phone: str) -> tuple[bool, int]:
    """Verifica si los primeros 2 o 3 dígitos corresponden a un NIR mexicano registrado (IFT)."""
    prefix2 = phone[:2]
    if prefix2 in MEXICAN_2_DIGIT_NIRS:
        return True, 2

    prefix3 = phone[:3]
    if prefix3 in _EXCLUDED_3_DIGIT_NIRS:
        return False, 3

    code = int(prefix3)
    for start, end in _MEXICAN_3_DIGIT_RANGES:
        if start <= code <= end:
            return True, 3
    return False, 3


def validate_mexican_phone(value: Any) -> str:
    """Valida teléfono celular/fijo mexicano de 10 dígitos (normaliza prefijo puro 52/521)."""
    if not isinstance(value, str):
        raise ValueError("El teléfono debe ser una cadena de 10 dígitos numéricos.")

    if not re.fullmatch(r"[0-9]+", value):
        raise ValueError(
            "El teléfono debe contener únicamente 10 dígitos numéricos "
            "(sin símbolos como +, espacios ni letras)."
        )

    if len(value) == 13 and value.startswith("521"):
        value = value[3:]
    elif len(value) == 12 and value.startswith("52"):
        value = value[2:]

    if len(value) != 10:
        raise ValueError(
            "El teléfono debe contener exactamente 10 dígitos numéricos "
            "(o 12/13 dígitos con prefijo 52/521 sin símbolos)."
        )

    is_valid_nir, nir_len = _is_valid_mexican_nir(value)
    if not is_valid_nir:
        raise ValueError(
            "El teléfono no corresponde a un prefijo (LADA/NIR) registrado en México."
        )

    if len(set(value)) == 1 or value in _DEGENERATE_SEQUENCES:
        raise ValueError("El teléfono no puede ser una secuencia repetitiva o ficticia.")

    subscriber = value[nir_len:]
    if set(subscriber) == {"0"}:
        raise ValueError("El número de suscriptor no puede ser todo ceros.")

    return value


def validate_strict_money(
    value: Any,
    *,
    field_name: str = "monto",
    min_amount: Decimal = Decimal("0.01"),
    max_amount: Decimal = Decimal("999999.99"),
) -> Decimal:
    """Valida montos monetarios estrictos con Decimal, sin '+' ni >2 decimales ni >6 dígitos."""
    if isinstance(value, bool):
        raise ValueError(f"{field_name} debe ser un número válido.")

    if isinstance(value, str):
        if "+" in value or "-" in value or not re.fullmatch(r"\d+(\.\d{1,2})?", value):
            raise ValueError(
                f"{field_name} debe ser un número positivo sin símbolos (+, -, comas) "
                "y con máximo 2 decimales."
            )
        raw = value
    elif isinstance(value, (int, float, Decimal)):
        raw = str(value)
    else:
        raise ValueError(f"{field_name} debe ser un valor numérico válido.")

    try:
        dec = Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError(f"{field_name} no es un número decimal válido.") from exc

    if not dec.is_finite():
        raise ValueError(f"{field_name} debe ser un número finito.")

    exp = dec.as_tuple().exponent
    if isinstance(exp, int) and exp < -2:
        raise ValueError(f"{field_name} admite máximo 2 decimales.")

    if dec < min_amount:
        raise ValueError(f"{field_name} debe ser mayor o igual a {min_amount}.")
    if dec > max_amount:
        raise ValueError(f"{field_name} excede el límite máximo permitido ({max_amount}).")

    return dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def validate_strict_int(
    value: Any,
    *,
    field_name: str,
    min_val: int = 1,
    max_val: int = 10000,
) -> int:
    """Valida enteros estrictos rechazando strings (como '+5' o 'abc'), floats y booleanos."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field_name} debe ser un número entero válido (sin texto ni símbolos).")
    if value < min_val or value > max_val:
        raise ValueError(f"{field_name} debe estar entre {min_val} y {max_val}.")
    return value


def validate_strict_ratio(
    value: Any,
    *,
    field_name: str = "porcentaje_cashback",
) -> Decimal:
    """Valida porcentajes decimales (0 < r <= 1.0) rechazando '+' y texto no numérico."""
    if isinstance(value, bool):
        raise ValueError(f"{field_name} debe ser un número decimal válido.")

    if isinstance(value, str):
        if "+" in value or "-" in value or not re.fullmatch(r"\d+(\.\d{1,4})?", value):
            raise ValueError(
                f"{field_name} debe ser un número decimal entre 0.0001 y 1.0 sin símbolos."
            )
        raw = value
    elif isinstance(value, (int, float, Decimal)):
        raw = str(value)
    else:
        raise ValueError(f"{field_name} debe ser un número decimal válido.")

    try:
        dec = Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError(f"{field_name} no es un número válido.") from exc

    if not dec.is_finite() or dec <= Decimal("0") or dec > Decimal("1"):
        raise ValueError(f"{field_name} debe ser mayor a 0 y menor o igual a 1.0.")

    exp = dec.as_tuple().exponent
    if isinstance(exp, int) and exp < -4:
        raise ValueError(f"{field_name} admite máximo 4 decimales.")

    return dec


def validate_safe_text(
    value: Any,
    *,
    field_name: str,
    min_len: int = 1,
    max_len: int = 120,
    forbid_plus: bool = True,
    max_words: int | None = None,
) -> str:
    """Sanitiza y valida textos libres bloqueando etiquetas HTML, '+' y exceso de palabras."""
    if not isinstance(value, str):
        raise ValueError(f"{field_name} debe ser una cadena de texto.")

    cleaned = " ".join(value.strip().split())
    if len(cleaned) < min_len:
        raise ValueError(f"{field_name} debe contener al menos {min_len} carácter(es).")
    if len(cleaned) > max_len:
        raise ValueError(f"{field_name} no debe exceder {max_len} caracteres.")
    if "<" in cleaned or ">" in cleaned:
        raise ValueError(f"{field_name} no puede contener caracteres HTML (< o >).")
    if forbid_plus and "+" in cleaned:
        raise ValueError(f"{field_name} no permite el símbolo '+'.")
    if max_words is not None and len(cleaned.split()) > max_words:
        raise ValueError(f"{field_name} no debe exceder {max_words} palabras.")

    return cleaned


def validate_safe_logo_url(value: Any) -> str | None:
    """Valida que logo_url use únicamente https:// (o http://localhost en desarrollo)."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("logo_url debe ser una cadena de texto válida.")
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > 255:
        raise ValueError("logo_url no debe exceder 255 caracteres.")
    if any(ch in cleaned for ch in (" ", "\t", "\n", "\r", "<", ">", '"', "'")):
        raise ValueError("logo_url contiene caracteres no permitidos.")
    lower = cleaned.lower()
    allowed_prefixes = ("https://", "http://localhost", "http://127.0.0.1")
    if not lower.startswith(allowed_prefixes):
        raise ValueError(
            "logo_url debe iniciar con https:// (o http://localhost en entorno local)."
        )
    return cleaned
