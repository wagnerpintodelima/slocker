import json
import logging
import re
import select
from time import monotonic

import psycopg2
from django.db import DatabaseError, connections, transaction


CANAL_HANDSHAKE = 'slock_agroline_handshake'
COORDENADA_PADRAO_AGROLINE = (-26.2075921, -52.6993134)
CAMPOS_LOCALIZACAO = ('id', 'device_number', 'version_current', 'lat', 'lon', 'satellites', 'updated_at')
logger = logging.getLogger(__name__)


def coordenada_agroline(valor, limite):
    texto = str(valor).strip() if valor is not None else ''
    if not re.fullmatch(r'[+-]?[0-9]+(?:[,.][0-9]+)?', texto):
        return None
    coordenada = float(texto.replace(',', '.'))
    return coordenada if -limite <= coordenada <= limite else None


def localizacao_agroline(registro, incluir_padrao=False):
    latitude = coordenada_agroline(registro['lat'], 90)
    longitude = coordenada_agroline(registro['lon'], 180)
    if latitude is None or longitude is None:
        return None
    padrao = (latitude, longitude) == COORDENADA_PADRAO_AGROLINE
    if padrao and not incluir_padrao:
        return None
    atualizado = registro['updated_at']
    return {
        'id': registro['id'],
        'device_number': registro['device_number'],
        'version_current': registro['version_current'],
        'latitude': latitude,
        'longitude': longitude,
        'coordenada_padrao': padrao,
        'satellites': registro['satellites'],
        'updated_at': atualizado.strftime('%d/%m/%Y %H:%M:%S') if atualizado else '',
    }


def notificar_handshake(registro):
    dados = {campo: getattr(registro, campo) for campo in CAMPOS_LOCALIZACAO}
    evento = json.dumps({
        'device_number': registro.device_number,
        'device': localizacao_agroline(dados, incluir_padrao=True),
    }, ensure_ascii=True)

    def publicar():
        try:
            with connections['default'].cursor() as cursor:
                cursor.execute('SELECT pg_notify(%s, %s)', [CANAL_HANDSHAKE, evento])
        except DatabaseError:
            logger.exception('Falha ao enviar evento de handshake do AgroLine.')

    transaction.on_commit(publicar)


def ouvir_handshakes(parametros):
    conexao = None
    try:
        conexao = psycopg2.connect(**dict(parametros, connect_timeout=5))
        conexao.autocommit = True
        with conexao.cursor() as cursor:
            cursor.execute('LISTEN ' + CANAL_HANDSHAKE)
        yield 'retry: 5000\n\n'

        limite = monotonic() + 300
        while monotonic() < limite:
            prontos, _, _ = select.select([conexao], [], [], min(15, max(0, limite - monotonic())))
            if not prontos:
                yield ': conectado\n\n'
                continue
            conexao.poll()
            eventos, conexao.notifies[:] = conexao.notifies[:], []
            for evento in eventos:
                yield 'event: handshake\ndata: {}\n\n'.format(evento.payload)
    except (psycopg2.Error, OSError):
        logger.warning('Conexão de eventos do AgroLine interrompida.', exc_info=True)
    finally:
        if conexao is not None:
            conexao.close()
