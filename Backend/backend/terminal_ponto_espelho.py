"""Monta o espelho diário a partir das marcações e da jornada atual."""

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from itertools import zip_longest

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from backend.models import (
    TerminalPontoAjuste, TerminalPontoCalendario, TerminalPontoColaborador,
    TerminalPontoMarcacaoTratada, TerminalPontoSaidaJustificada,
)


FERIADOS_NACIONAIS = {
    (1, 1): 'Confraternização Universal',
    (4, 21): 'Tiradentes',
    (5, 1): 'Dia do Trabalho',
    (9, 7): 'Independência do Brasil',
    (10, 12): 'Nossa Senhora Aparecida',
    (11, 2): 'Finados',
    (11, 15): 'Proclamação da República',
    (11, 20): 'Dia da Consciência Negra',
    (12, 25): 'Natal',
}


def montar_espelho(empresa, terminal, colaboradores, inicio, fim):
    fuso = timezone.get_current_timezone()
    agora = datetime.now(fuso)
    fuso_banco = fuso if settings.USE_TZ else None
    limite_inicio = datetime.combine(inicio, time.min, fuso_banco)
    limite_fim = datetime.combine(fim, time.max, fuso_banco)
    ate_agora = Q(marcado_em__lte=agora if settings.USE_TZ else agora.replace(tzinfo=None))
    if terminal is not None and terminal.status is False:
        ate_agora |= Q(original__foto='[SIMULACAO SEM FOTO]')
    pessoas = TerminalPontoColaborador.objects.filter(client=empresa)
    if colaboradores:
        pessoas = pessoas.filter(pk__in=colaboradores)
    marcacoes = TerminalPontoMarcacaoTratada.objects.filter(ate_agora,
        colaborador__in=pessoas, marcado_em__range=(limite_inicio, limite_fim),
    )
    if terminal:
        marcacoes = marcacoes.filter(terminal=terminal)
        pessoas = pessoas.filter(Q(terminais=terminal) | Q(pk__in=marcacoes.values('colaborador'))).distinct()

    por_dia = defaultdict(list)
    ids_por_dia = defaultdict(list)
    intervencoes = defaultdict(list)
    for pessoa_id, instante, original, considerada, batida_id in marcacoes.order_by('marcado_em', 'id').values_list(
        'colaborador_id', 'marcado_em', 'original_id', 'considerada', 'id',
    ):
        if timezone.is_aware(instante):
            instante = timezone.localtime(instante, fuso)
        chave = (pessoa_id, instante.date())
        if considerada:
            por_dia[chave].append(instante)
            ids_por_dia[chave].append(batida_id)
        if not original or not considerada:
            if not considerada:
                rotulo = 'Desconsiderada' if original else 'Manual desconsiderada'
            else:
                rotulo = 'Incluída'
            intervencoes[chave].append((instante, rotulo))

    saidas_justificadas = {}
    for saida_id, retorno_id, minutos in TerminalPontoSaidaJustificada.objects.filter(
        saida__in=marcacoes,
    ).order_by('-pk').values_list('saida_id', 'retorno_id', 'minutos_abonados'):
        saidas_justificadas.setdefault((saida_id, retorno_id), minutos)

    ausencias_por_pessoa = defaultdict(list)
    for pessoa_id, primeiro, ultimo in TerminalPontoAjuste.objects.filter(
        colaborador__in=pessoas, acao=TerminalPontoAjuste.AUSENCIA, revogacao__isnull=True,
        inicio_ausencia__lte=fim, fim_ausencia__gte=inicio,
    ).values_list('colaborador_id', 'inicio_ausencia', 'fim_ausencia'):
        ausencias_por_pessoa[pessoa_id].append((primeiro, ultimo))

    calendario = {
        item.data: item for item in TerminalPontoCalendario.objects.filter(
            client=empresa, data__range=(inicio, fim),
        )
    }
    dias = []
    for n in range((fim - inicio).days + 1):
        dia = inicio + timedelta(days=n)
        excecao = calendario.get(dia)
        feriado = nome_feriado(dia)
        fim_de_semana = dia.weekday() >= 5
        dias.append((
            dia,
            excecao.descricao if excecao else feriado,
            excecao.jornada_prevista if excecao else not (feriado or fim_de_semana),
            fim_de_semana,
        ))
    espelho = []
    for pessoa in pessoas.select_related('jornada').order_by('nome', 'codigo'):
        linhas = []
        for dia, descricao_calendario, jornada_prevista, fim_de_semana in dias:
            chave = (pessoa.pk, dia)
            batidas = por_dia.get(chave, [])
            if dia <= agora.date() or batidas:
                ids = ids_por_dia[chave]
                pausas = zip(ids[1::2], ids[2::2])
                decisoes = [saidas_justificadas[par] for par in pausas if par in saidas_justificadas]
                linha = montar_dia(dia, pessoa.jornada, batidas, jornada_prevista, sum(decisoes))
                linha['tem_saida_justificada'] = bool(decisoes)
            else:
                linha = {'data': dia, 'situacao': 'futuro', 'horarios': [None] * 4}
            linha.update(
                descricao_calendario=descricao_calendario,
                jornada_prevista=jornada_prevista,
                fim_de_semana=fim_de_semana,
                intervencoes=intervencoes.get(chave, []),
                ausencia=any(primeiro <= dia <= ultimo for primeiro, ultimo in ausencias_por_pessoa[pessoa.pk]),
            )
            linhas.append(linha)
        resumo = totalizar(linhas)
        if pessoa.jornada:
            carga_diaria = pessoa.jornada.minutos_previstos
            resumo.update(
                carga_diaria=formatar_duracao(carga_diaria),
                carga_semanal=formatar_duracao(carga_diaria * 5),
            )
        espelho.append((pessoa, linhas, resumo))
    return espelho


def nome_feriado(dia):
    if (dia.month, dia.day) == (11, 20) and dia.year < 2024:
        return None
    if dia.month in (3, 4) and dia == domingo_de_pascoa(dia.year) - timedelta(days=2):
        return 'Paixão de Cristo'
    return FERIADOS_NACIONAIS.get((dia.month, dia.day))


def domingo_de_pascoa(ano):
    # Algoritmo gregoriano de Meeus/Jones/Butcher.
    ciclo_lunar = ano % 19
    seculo, ano_no_seculo = divmod(ano, 100)
    ajuste_solar, resto_seculo = divmod(seculo, 4)
    ajuste_lunar = (seculo - (seculo + 8) // 25 + 1) // 3
    lua_cheia = (19 * ciclo_lunar + seculo - ajuste_solar - ajuste_lunar + 15) % 30
    quadrenios, resto_ano = divmod(ano_no_seculo, 4)
    domingo = (32 + 2 * resto_seculo + 2 * quadrenios - lua_cheia - resto_ano) % 7
    correcao = (ciclo_lunar + 11 * lua_cheia + 22 * domingo) // 451
    mes, dia = divmod(lua_cheia + domingo - 7 * correcao + 114, 31)
    return date(ano, mes, dia + 1)


def montar_dia(dia, jornada, batidas, jornada_prevista, abono=0):
    if jornada_prevista:
        minutos_previstos = jornada.minutos_previstos if jornada else None
    else:
        minutos_previstos = 0
    linha = {
        'data': dia,
        'horarios': distribuir_horarios(batidas),
        'pares_extras': list(zip_longest(batidas[4::2], batidas[5::2])),
        'tem_batidas': bool(batidas),
        'previsto': formatar_minutos(minutos_previstos) if minutos_previstos is not None else '—',
        'trabalhado': '—',
        'saldo': 'Sem batidas' if not batidas else 'Sem jornada',
        'situacao': 'pendente',
    }
    if not batidas:
        if not jornada_prevista:
            linha['saldo'] = 'Sem jornada prevista'
        return linha

    if minutos_previstos is None:
        return linha

    if len(batidas) % 2:
        linha['saldo'] = 'Batida sem par · Conferir'
        return linha

    trabalhado = sum(
        (saida - entrada).total_seconds()
        for entrada, saida in zip(batidas[::2], batidas[1::2])
    )
    if any(anterior >= atual for anterior, atual in zip(batidas, batidas[1:])):
        linha['saldo'] = 'Conferir batidas'
        return linha

    minutos_trabalhados = int(trabalhado // 60)
    abono_aplicado = min(abono, max(0, minutos_previstos - minutos_trabalhados))
    linha.update(
        minutos=(minutos_previstos, minutos_trabalhados),
        abono_aplicado=abono_aplicado,
        abono=formatar_duracao(abono_aplicado) if abono_aplicado else '',
        **montar_saldo(minutos_previstos, minutos_trabalhados, abono_aplicado),
    )
    return linha


def distribuir_horarios(batidas):
    if len(batidas) == 2:
        return [batidas[0], None, None, batidas[1]]
    horarios = [None] * 4
    horarios[:min(len(batidas), 4)] = batidas[:4]
    return horarios


def totalizar(linhas):
    positivos = negativos = dias_especiais = total_trabalhado = 0
    for linha in linhas:
        if 'minutos' not in linha:
            continue
        previsto, trabalhado = linha['minutos']
        total_trabalhado += trabalhado
        if not linha['jornada_prevista']:
            dias_especiais += trabalhado
        elif trabalhado >= previsto:
            positivos += trabalhado - previsto
        else:
            negativos += previsto - trabalhado - linha['abono_aplicado']
    return {
        'positivos': formatar_duracao(positivos),
        'negativos': formatar_duracao(negativos),
        'dias_especiais': formatar_duracao(dias_especiais),
        'trabalhado': formatar_duracao(total_trabalhado),
    }


def montar_saldo(previstos, trabalhados, abono=0):
    saldo = trabalhados + abono - previstos
    sinal = '+' if saldo > 0 else '−' if saldo < 0 else ''
    horas, minutos = divmod(abs(saldo), 60)
    return {
        'previsto': formatar_minutos(previstos),
        'trabalhado': formatar_duracao(trabalhados),
        'saldo': sinal + formatar_minutos(abs(saldo)),
        'diferenca': f'{horas}h{minutos:02d}m' if horas else f'{minutos}m',
        'situacao': 'negativo' if saldo < 0 else 'positivo',
    }


def formatar_minutos(total):
    horas, minutos = divmod(total, 60)
    return f'{horas:02d}:{minutos:02d}'


def formatar_duracao(total):
    horas, minutos = divmod(total, 60)
    return f'{horas:02d}h{minutos:02d}m'
