"""Consulta batidas tratadas e registra decisões de revisão."""

from datetime import datetime, time

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from backend.models import TerminalPontoAjuste as Ajuste
from backend.models import TerminalPontoColaborador, TerminalPontoMarcacaoTratada as Tratada, TerminalPontoSaidaJustificada


def intervalos_entre_batidas(marcacoes):
    return [
        (saida, retorno)
        for saida, retorno in zip(marcacoes[1::2], marcacoes[2::2])
        if saida.marcado_em < retorno.marcado_em
    ]


@transaction.atomic
def registrar_saida_justificada(colaborador, dia, dados, usuario):
    TerminalPontoColaborador.objects.select_for_update().get(pk=colaborador.pk)
    batidas = list(Tratada.objects.filter(
        colaborador=colaborador, considerada=True,
        marcado_em__range=(instante_local(dia, time.min), instante_local(dia, time.max)),
    ).order_by('marcado_em', 'id'))
    for saida, retorno in intervalos_entre_batidas(batidas):
        if dados['intervalo'] != f'{saida.pk}:{retorno.pk}':
            continue
        duracao = int((retorno.marcado_em - saida.marcado_em).total_seconds() // 60)
        minutos = 0
        if dados['com_abono'] == 'sim':
            minutos = dados['minutos_abonados'] if dados['minutos_abonados'] is not None else duracao
            if not 1 <= minutos <= duracao:
                raise ValidationError('Informe minutos de abono entre 1 e a duração do intervalo.')
        return TerminalPontoSaidaJustificada.objects.create(
            saida=saida, retorno=retorno, minutos_abonados=minutos,
            justificativa=dados['justificativa'], criado_por=usuario,
        )
    raise ValidationError('O intervalo mudou. Atualize a tela e selecione as batidas atuais.')


def instante_local(dia, hora):
    instante = datetime.combine(dia, hora)
    return timezone.make_aware(instante) if settings.USE_TZ else instante


def alertas_duplicidade(marcacoes, historico):
    decisoes = {}
    for ajuste in historico:
        decisoes.setdefault(ajuste.marcacao_id, ajuste.acao)
    alertas = set()
    anterior = None
    for marcacao in marcacoes:
        if not marcacao.original_id or not marcacao.considerada:
            continue
        if (anterior is not None and (marcacao.marcado_em - anterior.marcado_em).total_seconds() < 60
                and decisoes.get(marcacao.pk) != Ajuste.CONFIRMAR):
            alertas.add(marcacao.pk)
        anterior = marcacao
    return alertas


@transaction.atomic
def registrar_ajuste(colaborador, dia, dados, usuario):
    # O bloqueio serializa as decisões manuais sobre a ficha.
    TerminalPontoColaborador.objects.select_for_update().get(pk=colaborador.pk)
    acao = dados['acao']
    ajuste = Ajuste(
        colaborador=colaborador, acao=acao, justificativa=dados['justificativa'], criado_por=usuario,
    )
    alvo = dados.get('marcacao')
    if alvo:
        alvo = Tratada.objects.select_for_update().get(pk=alvo.pk, colaborador=colaborador)
        ajuste.marcacao = alvo

    if acao in (Ajuste.INCLUIR, Ajuste.CORRIGIR):
        instante = instante_local(dia, dados['horario'])
        agora = datetime.now(timezone.get_current_timezone())
        if instante > (agora if settings.USE_TZ else agora.replace(tzinfo=None)):
            raise ValidationError('Informe um horário que já ocorreu.')
        if acao == Ajuste.CORRIGIR and (not alvo.considerada or alvo.marcado_em == instante):
            raise ValidationError('Selecione uma batida considerada e informe um horário diferente.')
        if Tratada.objects.filter(colaborador=colaborador, marcado_em=instante, considerada=True).exists():
            raise ValidationError('Já existe uma batida considerada nesse horário.')
        nova = Tratada.objects.create(
            colaborador=colaborador, terminal_id=alvo.terminal_id if alvo else None, marcado_em=instante,
        )
        if acao == Ajuste.INCLUIR:
            ajuste.marcacao = nova
        else:
            alvo.considerada = False
            alvo.save(update_fields=['considerada'])
            ajuste.substituta = nova
    elif acao in (Ajuste.DESCONSIDERAR, Ajuste.RESTABELECER):
        considerar = acao == Ajuste.RESTABELECER
        if alvo.considerada == considerar:
            raise ValidationError('A marcação já está nessa situação.')
        if considerar:
            substituida = alvo
            while True:
                ultima = Ajuste.objects.filter(marcacao=substituida).select_related('substituta').order_by('-id').first()
                if not ultima or ultima.acao != Ajuste.CORRIGIR:
                    break
                substituida = ultima.substituta
                if substituida.considerada:
                    raise ValidationError('Desconsidere primeiro a marcação que substituiu esta batida.')
        alvo.considerada = considerar
        alvo.save(update_fields=['considerada'])
    elif acao == Ajuste.CONFIRMAR:
        if not alvo.considerada or not alvo.original_id:
            raise ValidationError('Selecione uma batida original considerada.')
    elif acao == Ajuste.AUSENCIA:
        ajuste.inicio_ausencia = dia
        ajuste.fim_ausencia = dados['fim_ausencia']
    elif acao == Ajuste.REVOGAR_AUSENCIA:
        ajuste.revoga = dados['ausencia']
        if Ajuste.objects.filter(revoga=ajuste.revoga).exists():
            raise ValidationError('Essa ausência já foi revogada.')

    ajuste.save()
