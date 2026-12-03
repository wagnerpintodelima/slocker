"""Normaliza telefones brasileiros para o formato usado nas notificações."""

import re


def normalizar_telefone(valor):
    if valor is None or isinstance(valor, str) and not valor.strip():
        return None
    if not isinstance(valor, str) or not re.fullmatch(r"\+?[0-9() .-]+", valor.strip()):
        raise ValueError("Informe um telefone brasileiro com DDD.")
    texto = valor.strip()
    digitos = re.sub(r"[^0-9]", "", texto)
    if not texto.startswith("+") and len(digitos) in (10, 11):
        digitos = "55" + digitos
    if not re.fullmatch(r"55[1-9][0-9][0-9]{8,9}", digitos):
        raise ValueError("Informe um telefone brasileiro com DDD.")
    return digitos
