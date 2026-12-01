import calendar
from datetime import date, datetime
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from backend.Controller.TerminalPontoController import empresa_selecionada, selecionar_empresa
from backend.models import TerminalPontoCalendario
from backend.terminal_ponto_espelho import nome_feriado
from backend.terminal_ponto_forms import TerminalPontoCalendarioForm


@login_required
@require_safe
def calendarioIndexView(request):
    if 'client' not in request.GET:
        return selecionar_empresa(request, 'Calendário da empresa', 'TerminalPontoCalendarioIndexView')

    empresa = empresa_selecionada(request)
    mes = mes_selecionado(request)
    ultimo = calendar.monthrange(mes.year, mes.month)[1]
    excecoes = {
        item.data: item for item in TerminalPontoCalendario.objects.filter(
            client=empresa, data__range=(mes, mes.replace(day=ultimo)),
        )
    }
    semanas = []
    for semana in calendar.Calendar().monthdayscalendar(mes.year, mes.month):
        dias = []
        for numero in semana:
            if not numero:
                dias.append(None)
                continue

            data = mes.replace(day=numero)
            excecao = excecoes.get(data)
            feriado = nome_feriado(data)
            dias.append({
                'data': data,
                'excecao': excecao,
                'feriado': feriado,
                'fim_semana': data.weekday() >= 5,
                'url': calendario_url(
                    'TerminalPontoCalendarioEditView' if excecao else 'TerminalPontoCalendarioNewView',
                    empresa, mes, excecao.pk if excecao else None, data=data if not excecao else None,
                ),
            })
        semanas.append(dias)
    anterior = mes_anterior(mes)
    proximo = mes_seguinte(mes)
    return render(request, 'TerminalPonto/calendario.html', {
        'empresa': empresa, 'mes': mes, 'semanas': semanas,
        'anterior_url': calendario_url('TerminalPontoCalendarioIndexView', empresa, anterior) if anterior else '',
        'proximo_url': calendario_url('TerminalPontoCalendarioIndexView', empresa, proximo) if proximo else '',
        'novo_url': calendario_url('TerminalPontoCalendarioNewView', empresa, mes),
    })



@login_required
@require_http_methods(['GET', 'POST'])
def calendarioFormView(request, item_id=None):
    empresa = empresa_selecionada(request)
    mes = mes_selecionado(request)
    data = request.GET.get('data')
    try:
        data_inicial = datetime.strptime(data, '%Y-%m-%d').date() if data else mes
    except ValueError as erro:
        raise Http404('Data inválida.') from erro
    item = (
        get_object_or_404(TerminalPontoCalendario, client=empresa, pk=item_id)
        if item_id is not None else TerminalPontoCalendario(client=empresa, data=data_inicial)
    )
    form = TerminalPontoCalendarioForm(request.POST if request.method == 'POST' else None, instance=item)
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                excecao = form.save(commit=False)
                if item_id is None:
                    excecao.created_by_id = request.user.pk
                excecao.updated_by_id = request.user.pk
                excecao.save()
        except IntegrityError:
            form.add_error('data', 'Não foi possível salvar. Confira se já existe uma configuração para esta data.')
        else:
            messages.success(request, 'Data salva no calendário.')
            return redirect(calendario_url('TerminalPontoCalendarioIndexView', empresa, excecao.data))

    return render(request, 'TerminalPonto/form.html', {
        'empresa': empresa, 'form': form,
        'titulo': 'Editar data do calendário' if item_id is not None else 'Configurar data do calendário',
        'voltar_url': calendario_url('TerminalPontoCalendarioIndexView', empresa, mes),
        'excluir_url': calendario_url('TerminalPontoCalendarioDeleteAction', empresa, mes, item_id) if item_id is not None else '',
    })



@login_required
@require_POST
def calendarioDeleteAction(request, item_id):
    empresa = empresa_selecionada(request)
    mes = mes_selecionado(request)
    excecao = get_object_or_404(TerminalPontoCalendario, client=empresa, pk=item_id)
    excecao.delete()
    messages.success(request, 'Configuração removida. O dia voltou ao padrão do calendário.')
    return redirect(calendario_url('TerminalPontoCalendarioIndexView', empresa, mes))



def mes_selecionado(request):
    mes = request.GET.get('mes')
    if not mes:
        return datetime.now(timezone.get_current_timezone()).date().replace(day=1)
    try:
        return datetime.strptime(mes, '%Y-%m').date()
    except ValueError as erro:
        raise Http404('Mês inválido.') from erro


def calendario_url(rota, empresa, mes, item_id=None, *, data=None):
    argumentos = [item_id] if item_id is not None else []
    parametros = {'client': empresa.pk, 'mes': mes.isoformat()[:7]}
    if data is not None:
        parametros['data'] = data.isoformat()
    return reverse(rota, args=argumentos) + '?' + urlencode(parametros)


def mes_anterior(mes):
    if mes.month > 1:
        return mes.replace(month=mes.month - 1)
    if mes.year > date.min.year:
        return mes.replace(year=mes.year - 1, month=12)
    return None


def mes_seguinte(mes):
    if mes.month < 12:
        return mes.replace(month=mes.month + 1)
    if mes.year < date.max.year:
        return mes.replace(year=mes.year + 1, month=1)
    return None
