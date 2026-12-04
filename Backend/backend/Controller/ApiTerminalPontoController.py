import base64
import hashlib
import json
import logging
import os
import re
from time import time
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID
from django.conf import settings
from django.core.exceptions import RequestDataTooBig, ValidationError
from django.core.validators import validate_email

from backend.terminal_ponto_telefone import normalizar_telefone
from django.db import DatabaseError, transaction
from django.http import JsonResponse
from django.utils import timezone as django_timezone
from django.utils.crypto import constant_time_compare
from django.utils.dateparse import parse_datetime
from django.utils.html import escape, format_html
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST
from backend.Controller.BaseController import doLog
from backend.Controller.BaseController import getHashSMX as getHash
from backend.models import TerminalPonto, TerminalPontoColaborador, TerminalPontoMarcacao, TerminalPontoTemperatura
from backend.terminal_ponto_hermes import CONECTADO, DESCONECTADO, INACESSIVEL, receber_sinal


PASTA_PONTO = Path("backend/upload/terminal/ponto")
logger = logging.getLogger(__name__)


@csrf_exempt
@require_POST
def new(request):
    dados, erro = ler_json_autorizado(request)
    if erro is not None:
        return erro

    if not isinstance(dados, list):
        return resposta(processar_marcacao(dados))
    if not dados:
        return resposta(resultado(400, "O lote precisa ter pelo menos uma marcação."))

    resultados = [
        {"indice": indice, **processar_marcacao(marcacao)}
        for indice, marcacao in enumerate(dados)
    ]
    status_lote = max(item["status"] for item in resultados)
    return resposta(resultado(status_lote, "Consulte o resultado de cada item.", resultados=resultados))



@csrf_exempt
@require_POST
def colaboradores(request):
    dados, erro = ler_json_autorizado(request)
    if erro is not None:
        return erro

    try:
        terminal_uuid, registros = validar_colaboradores(dados)
    except ValidationError as exc:
        return resposta(resultado(400, exc.messages[0]))

    terminal, erro = buscar_terminal(terminal_uuid)
    if erro is not None:
        return resposta(erro)

    pasta_empresa = nome_pasta_empresa(terminal)
    if any(foto is not None for _, _, foto in registros) and not pasta_empresa:
        return resposta(resultado(409, "O cliente não tem uma razão social válida para a pasta de fotos."))

    criados = 0
    try:
        with transaction.atomic():
            for codigo, campos, foto in registros:
                colaborador, criado = TerminalPontoColaborador.objects.select_for_update().get_or_create(
                    client_id=terminal.client_id, codigo=codigo, defaults=campos,
                )
                if criado:
                    colaborador.terminais.add(terminal)
                elif not colaborador.terminais.filter(pk=terminal.pk).exists():
                    transaction.set_rollback(True)
                    return resposta(resultado(
                        409, f"Vincule a matrícula {codigo} a este terminal no cadastro de colaboradores.",
                    ))

                if foto is not None:
                    digest = hashlib.sha256(codigo.encode("utf-8") + b"\0" + foto).hexdigest()
                    caminho = PASTA_PONTO / pasta_empresa / "colaboradores" / f"{terminal.pk}-{digest}.jpg"
                    if not salvar_foto(caminho, foto):
                        raise OSError("Foto existente com conteúdo diferente.")
                    campos["foto"] = caminho.as_posix()

                for campo, valor in campos.items():
                    setattr(colaborador, campo, valor)
                colaborador.save(
                    update_fields=[*campos, "updated_at"],
                )
                criados += int(criado)
    except OSError:
        logger.exception("Falha ao salvar foto de colaborador do terminal %s.", terminal.pk)
        return resposta(resultado(500, "Não foi possível salvar a foto do colaborador."))

    return resposta(resultado(
        200, "Colaboradores sincronizados.",
        terminal_uuid=terminal.uuid,
        recebidos=len(registros),
        criados=criados,
        atualizados=len(registros) - criados,
    ))



@require_GET
@never_cache
def showHash(request):
    if (not getattr(settings, "TERMINAL_PONTO_DEBUG_HASH", False)
            or request.META.get("REMOTE_ADDR") not in {"127.0.0.1", "::1"}):
        return resposta(resultado(404, "Rota de teste indisponível."))
    return JsonResponse({"hash": getHash()})


@csrf_exempt
@require_POST
def hermesStatus(request):
    dados, erro = ler_json_autorizado(request)
    if erro is not None:
        return erro
    if not isinstance(dados, dict):
        return resposta(resultado(400, "Sinal inválido."))
    uuid, estado, amostra = dados.get("terminal_uuid"), dados.get("estado"), dados.get("amostra")
    if (not isinstance(uuid, str) or not uuid.strip() or len(uuid) > 128
            or estado not in (CONECTADO, DESCONECTADO, INACESSIVEL)
            or type(amostra) is not int or abs(amostra - int(time() // 300)) > 1):
        return resposta(resultado(400, "Terminal, estado ou horário do sinal inválido."))
    terminal, erro = buscar_terminal(uuid.strip())
    if erro is not None:
        return resposta(erro)
    try:
        temperaturas = validar_temperaturas(terminal, dados.get("temperaturas", []))
    except ValidationError as exc:
        return resposta(resultado(400, exc.messages[0]))
    with transaction.atomic():
        receber_sinal(terminal, amostra, estado, django_timezone.now())
        if temperaturas:
            TerminalPontoTemperatura.objects.bulk_create(temperaturas, ignore_conflicts=True)
    return resposta(resultado(200, "Sinal recebido.", temperaturas_recebidas=len(temperaturas)))


def validar_temperaturas(terminal, dados):
    if not isinstance(dados, list) or len(dados) > 288:
        raise ValidationError("Envie até 288 leituras de temperatura.")
    agora = int(time())
    leituras = []
    for item in dados:
        if not isinstance(item, dict):
            raise ValidationError("Leitura de temperatura inválida.")
        instante, temperatura = item.get("medido_em_utc"), item.get("temperatura_millic")
        if (type(instante) is not int or not 1577836800 <= instante <= agora + 300
                or type(temperatura) is not int or not -40000 <= temperatura <= 150000):
            raise ValidationError("Horário ou valor de temperatura inválido.")
        medido_em = datetime.fromtimestamp(instante, timezone.utc)
        if not settings.USE_TZ:
            medido_em = django_timezone.make_naive(medido_em)
        leituras.append(TerminalPontoTemperatura(
            terminal=terminal, amostra=instante // 300, medido_em=medido_em,
            temperatura_millic=temperatura,
        ))
    return leituras


def ler_json_autorizado(request):
    authorization = request.headers.get("Authorization", "")
    if not constant_time_compare(authorization, getHash()):
        return None, resposta(resultado(403, "Autorização inválida."))

    try:
        dados = json.loads(request.body.decode("utf-8"))
    except RequestDataTooBig:
        return None, resposta(resultado(413, "O JSON excede o tamanho máximo permitido."))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, resposta(resultado(400, "Envie um JSON válido em UTF-8."))
    return dados, None


def buscar_terminal(terminal_uuid):
    try:
        terminal = TerminalPonto.objects.select_related("client").get(
            uuid=terminal_uuid, status=True
        )
    except TerminalPonto.DoesNotExist:
        return None, resultado(404, "Terminal desconhecido ou inativo.")
    except TerminalPonto.MultipleObjectsReturned:
        return None, resultado(409, "O UUID está associado a mais de um terminal ativo.")
    return terminal, None


def validar_colaboradores(dados):
    if not isinstance(dados, dict):
        raise ValidationError("Envie um objeto JSON com terminal_uuid e colaboradores.")
    terminal_uuid = dados.get("terminal_uuid")
    if not isinstance(terminal_uuid, str) or not terminal_uuid.strip():
        raise ValidationError("Campo obrigatório ou inválido: terminal_uuid.")
    colaboradores = dados.get("colaboradores")
    if not isinstance(colaboradores, list):
        raise ValidationError("O campo colaboradores precisa ser uma lista.")

    registros = []
    codigos = set()
    for indice, item in enumerate(colaboradores):
        if not isinstance(item, dict):
            raise ValidationError(f"Colaborador {indice}: envie um objeto JSON.")
        codigo = item.get("codigo")
        nome = item.get("nome")
        ativo = item.get("ativo")
        if not isinstance(codigo, str) or not codigo.strip():
            raise ValidationError(f"Colaborador {indice}: informe codigo como texto.")
        if not isinstance(nome, str) or not nome.strip() or len(nome.strip()) > 100:
            raise ValidationError(f"Colaborador {indice}: informe nome com até 100 caracteres.")
        if type(ativo) not in (bool, int) or ativo not in (0, 1):
            raise ValidationError(f"Colaborador {indice}: informe ativo como booleano ou 0/1.")
        codigo = codigo.strip()
        if codigo in codigos:
            raise ValidationError(f"Colaborador {indice}: código repetido no lote.")

        campos = {"nome": nome.strip(), "status": bool(ativo)}
        if "email" in item:
            email = item["email"]
            if email is not None and not isinstance(email, str):
                raise ValidationError(f"Colaborador {indice}: e-mail inválido.")
            email = email.strip() if email is not None else ""
            if email:
                try:
                    if len(email) > 254:
                        raise ValidationError("E-mail muito longo.")
                    validate_email(email)
                except ValidationError:
                    raise ValidationError(f"Colaborador {indice}: e-mail inválido.")
            campos["email"] = email or None

        if "telefone" in item:
            try:
                campos["telefone"] = normalizar_telefone(item["telefone"])
            except ValueError as erro:
                raise ValidationError(f"Colaborador {indice}: {erro}") from erro

        codigos.add(codigo)
        foto = None
        if item.get("foto_base64") is not None:
            try:
                foto = decodificar_foto(item["foto_base64"])
            except ValidationError as erro:
                raise ValidationError(f"Colaborador {indice}: {erro.messages[0]}")

        registros.append((codigo, campos, foto))
    return terminal_uuid.strip(), registros


def resultado(status, descricao, **dados):
    return {"status": status, "description": descricao, **dados}


def resposta(dados):
    return JsonResponse(dados, status=dados["status"])


def nome_pasta_empresa(terminal):
    palavras = terminal.client.razao_social.split()
    pasta = re.sub(r"[^\w-]", "_", palavras[0].upper()) if palavras else ""
    return pasta if pasta.strip("_-") else ""


def decodificar_foto(valor):
    if not isinstance(valor, str) or not valor:
        raise ValidationError("foto_base64 precisa conter Base64 válido.")
    try:
        foto = base64.b64decode(valor, validate=True)
    except ValueError as erro:
        raise ValidationError("foto_base64 precisa conter Base64 válido.") from erro
    if not (foto.startswith(b"\xff\xd8\xff") and foto.endswith(b"\xff\xd9")):
        raise ValidationError("A foto precisa ser um arquivo JPEG.")
    return foto


def salvar_foto(caminho, foto):
    destino = Path(settings.BASE_DIR) / caminho
    pasta = destino.parent
    pasta.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=pasta, prefix=".foto-", delete=False) as arquivo:
        temporario = Path(arquivo.name)
        try:
            arquivo.write(foto)
            arquivo.close()
            try:
                os.link(temporario, destino)
            except FileExistsError:
                return destino.read_bytes() == foto
        finally:
            try:
                temporario.unlink()
            except FileNotFoundError:
                pass
    return True


def processar_marcacao(dados):
    if not isinstance(dados, dict):
        return resultado(400, "A marcação precisa ser um objeto JSON.")

    campos = ("id", "terminal_uuid", "funcionario_codigo", "marcado_em_utc", "foto_base64")
    for campo in campos:
        valor = dados.get(campo)
        if not isinstance(valor, str) or not valor.strip():
            return resultado(400, f"Campo obrigatório ou inválido: {campo}.")

    try:
        id_marcacao = UUID(dados["id"])
    except ValueError:
        return resultado(400, "O id da marcação precisa ser um UUID válido.")

    try:
        marcado_em = parse_datetime(dados["marcado_em_utc"])
    except ValueError:
        marcado_em = None
    if marcado_em is None or marcado_em.utcoffset() is None:
        return resultado(400, "Informe marcado_em_utc em ISO 8601 com fuso horário.")
    marcado_em = marcado_em.astimezone(timezone.utc)
    if not settings.USE_TZ:
        marcado_em = django_timezone.make_naive(marcado_em, django_timezone.get_default_timezone())

    try:
        foto = decodificar_foto(dados["foto_base64"])
    except ValidationError as erro:
        return resultado(400, erro.messages[0])

    terminal, erro = buscar_terminal(dados["terminal_uuid"].strip())
    if erro is not None:
        return erro

    pasta_empresa = nome_pasta_empresa(terminal)
    if not pasta_empresa:
        return resultado(409, "O cliente não tem uma razão social válida para a pasta de fotos.")

    caminho = PASTA_PONTO / pasta_empresa / "registros" / f"{id_marcacao}.jpg"
    try:
        with transaction.atomic():
            colaborador = TerminalPontoColaborador.objects.select_for_update().get(
                client_id=terminal.client_id, codigo=dados["funcionario_codigo"].strip(),
            )
            marcacao, criada = TerminalPontoMarcacao.objects.get_or_create(
                uuid=id_marcacao,
                defaults={
                    "colaborador": colaborador,
                    "terminal": terminal,
                    "marcado_em": marcado_em,
                    "foto": caminho.as_posix(),
                },
            )
            if (marcacao.colaborador_id != colaborador.pk or marcacao.terminal_id != terminal.pk
                    or marcacao.marcado_em != marcado_em):
                return resultado(409, "O UUID já pertence a outra marcação.")

            if criada and not colaborador.terminais.filter(pk=terminal.pk).exists():
                transaction.set_rollback(True)
                return resultado(404, "Colaborador não vinculado a este terminal.")

            if criada and not colaborador.status:
                transaction.set_rollback(True)
                return resultado(409, "O colaborador está inativo.")

            if not salvar_foto(Path(marcacao.foto), foto):
                transaction.set_rollback(True)
                return resultado(409, "Já existe outra foto para o UUID da marcação.")

            if criada and not settings.DEBUG:
                horario = django_timezone.localtime(marcado_em) if settings.USE_TZ else marcado_em
                detalhes = format_html(
                    ' · Matrícula {} · Terminal #{} · {}',
                    colaborador.codigo[:20], terminal.pk, horario.strftime('%d/%m/%Y %H:%M:%S'),
                )
                prefixo = '<b>PONTO REGISTRADO</b> · '
                limite_nome = 255 - len(prefixo) - len(detalhes)
                nome = colaborador.nome
                if len(escape(nome)) > limite_nome:
                    while len(escape(nome)) >= limite_nome:
                        nome = nome[:-1]
                    nome += '…'
                descricao = format_html('<b>PONTO REGISTRADO</b> · {}{}', nome, detalhes)
                doLog('Terminal Ponto', descricao, 2)
    except TerminalPontoColaborador.DoesNotExist:
        return resultado(404, "Colaborador desconhecido neste terminal.")
    except DatabaseError:
        logger.exception("Falha ao gravar marcação %s.", id_marcacao)
        return resultado(500, "Não foi possível gravar a marcação no banco.")
    except OSError:
        logger.exception("Falha ao salvar foto da marcação %s.", id_marcacao)
        return resultado(500, "Não foi possível salvar a foto.")
    return resultado(
        201 if criada else 200,
        "Marcação registrada." if criada else "Marcação já registrada.",
        id=str(id_marcacao), foto_salva=True,
    )
