from datetime import timedelta

from django.db import transaction
from django.utils.html import format_html

from backend.models import Log, TerminalPonto, TerminalPontoHermes, TerminalPontoHermesEmail


CONECTADO = 'conectado'
DESCONECTADO = 'desconectado'
INACESSIVEL = 'hermes_inacessivel'
SEM_SINAL = 'sem_comunicacao'
ESTADOS = {
    DESCONECTADO: 'WhatsApp desconectado',
    INACESSIVEL: 'Hermes inacessível',
    SEM_SINAL: 'Sem comunicação com o monitor',
}
LIMITE_SINAL = timedelta(minutes=12)


@transaction.atomic
def receber_sinal(terminal, amostra, estado, agora):
    TerminalPonto.objects.select_for_update().get(pk=terminal.pk)
    monitor = TerminalPontoHermes.objects.select_for_update().filter(terminal=terminal).first()
    if monitor is None:
        TerminalPontoHermes.objects.create(
            terminal=terminal, ultima_amostra=amostra, ultimo_sinal=agora,
            ultimo_estado=estado, falhas=int(estado != CONECTADO),
        )
        return
    if amostra <= monitor.ultima_amostra:
        return

    consecutiva = amostra == monitor.ultima_amostra + 1
    monitor.falhas = 0 if estado == CONECTADO else monitor.falhas + 1 if consecutiva else 1
    monitor.ultima_amostra = amostra
    monitor.ultimo_sinal = agora
    monitor.ultimo_estado = estado
    if estado == CONECTADO:
        atualizar_incidente(monitor, '', agora)
    elif monitor.falhas >= 2 or monitor.incidente:
        atualizar_incidente(monitor, estado, agora)
    monitor.save()


@transaction.atomic
def detectar_falta_de_sinal(agora):
    atrasados = TerminalPontoHermes.objects.select_for_update(of=("self",)).filter(
        terminal__status=True, ultimo_sinal__lte=agora - LIMITE_SINAL,
    ).exclude(incidente=SEM_SINAL)
    for monitor in atrasados:
        atualizar_incidente(monitor, SEM_SINAL, agora)
        monitor.save(update_fields=['incidente', 'incidente_desde'])


def atualizar_incidente(monitor, estado, agora):
    anterior = monitor.incidente
    if estado == anterior:
        return
    monitor.incidente = estado
    if not anterior or not estado:
        monitor.incidente_desde = agora if estado else None
    if not anterior and estado:
        TerminalPontoHermesEmail.objects.create(
            terminal_id=monitor.terminal_id, estado=estado, criado_em=agora,
        )
    if anterior and estado:
        titulo = 'ESTADO DO HERMES'
    elif estado:
        titulo = 'ALERTA HERMES'
    else:
        titulo = 'HERMES RESTABELECIDO'
    detalhe = ESTADOS.get(estado, 'WhatsApp conectado')
    Log.objects.create(
        titulo='Terminal Ponto', level=2 if estado else 1, created_at=agora,
        descricao=format_html('<b>{}</b> · Terminal #{} · {}', titulo, monitor.terminal_id, detalhe),
    )
