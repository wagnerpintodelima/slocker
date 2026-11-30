from datetime import datetime, time

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from backend.Controller.TerminalPontoController import empresa_selecionada, selecionar_empresa
from backend.models import TerminalPontoAjuste as Ajuste
from backend.models import TerminalPontoMarcacaoTratada as Tratada
from backend.terminal_ponto_ajuste_forms import AjustePontoForm, FiltroAjusteForm
from backend.terminal_ponto_tratamento import alertas_duplicidade, instante_local, registrar_ajuste


@login_required
@require_http_methods(['GET', 'POST'])
def ajustePontoView(request):
    if not request.user.is_staff:
        raise PermissionDenied
    if 'client' not in request.GET:
        return selecionar_empresa(request, 'Ajustes de Ponto', 'TerminalPontoAjusteView')

    empresa = empresa_selecionada(request)
    hoje = datetime.now(timezone.get_current_timezone()).date()
    filtro = FiltroAjusteForm(
        request.GET if 'colaborador' in request.GET or 'dia' in request.GET else None,
        empresa=empresa, initial={'dia': hoje},
    )
    contexto = {'empresa': empresa, 'filtro': filtro}
    if filtro.is_valid():
        colaborador, dia = filtro.cleaned_data['colaborador'], filtro.cleaned_data['dia']
        marcacoes = Tratada.objects.filter(
            colaborador=colaborador, marcado_em__range=(instante_local(dia, time.min), instante_local(dia, time.max)),
        ).select_related('terminal').order_by('marcado_em', 'pk')
        ajustes = Ajuste.objects.filter(colaborador=colaborador)
        ausencias = ajustes.filter(acao=Ajuste.AUSENCIA, inicio_ausencia__lte=dia, fim_ausencia__gte=dia)
        ativas = ausencias.filter(revogacao__isnull=True)
        historico = list(ajustes.filter(
            Q(marcacao__in=marcacoes) | Q(pk__in=ausencias) | Q(revoga__in=ausencias),
        ).select_related('marcacao', 'substituta', 'criado_por').order_by('-pk'))
        form = AjustePontoForm(
            request.POST if request.method == 'POST' else None,
            dia=dia, marcacoes=marcacoes, ausencias=ativas,
        )
        if request.method == 'POST' and form.is_valid():
            try:
                registrar_ajuste(colaborador, dia, form.cleaned_data, request.user)
            except ValidationError as erro:
                form.add_error(None, erro)
            else:
                messages.success(request, 'Ajuste registrado no histórico.')
                return redirect(request.get_full_path())
        contexto.update(
            colaborador=colaborador, dia=dia, marcacoes=marcacoes, ausencias=ativas,
            alertas=alertas_duplicidade(marcacoes, historico), historico=historico, form=form,
        )

    return render(request, 'TerminalPonto/ajustes.html', contexto)
