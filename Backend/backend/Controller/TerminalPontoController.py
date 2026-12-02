import logging
from pathlib import Path, PurePosixPath
from urllib.parse import urlencode
from uuid import uuid4

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.files.storage import default_storage
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from backend.models import (
    Client, TerminalPonto, TerminalPontoAjuste, TerminalPontoColaborador, TerminalPontoJornada,
    TerminalPontoMarcacao, TerminalPontoMarcacaoTratada,
)
from backend.terminal_ponto_espelho import montar_espelho
from backend.terminal_ponto_forms import (
    TerminalPontoColaboradorForm, TerminalPontoEspelhoForm, TerminalPontoForm, TerminalPontoJornadaForm,
)


PASTA_FOTOS = 'backend/upload/terminal/colaboradores/'
logger = logging.getLogger(__name__)


@login_required
@require_safe
def terminalIndexView(request):
    return render(request, 'TerminalPonto/terminais.html', {
        'data': TerminalPonto.objects.select_related('client').order_by('client__razao_social', 'nome'),
    })


@login_required
@require_http_methods(['GET', 'POST'])
def terminalFormView(request, item_id=None):
    item = get_object_or_404(TerminalPonto, pk=item_id) if item_id is not None else None
    form = TerminalPontoForm(request.POST if request.method == 'POST' else None, instance=item)
    if request.method == 'POST' and form.is_valid():
        terminal = form.save(commit=False)
        if item is None:
            terminal.created_by = request.user.pk
        if not terminal.uuid:
            terminal.uuid = str(uuid4())
        terminal.updated_by = request.user.pk
        terminal.save()
        messages.success(request, 'Terminal salvo com sucesso.')
        return redirect('TerminalPontoIndexView')
    return render(request, 'TerminalPonto/form.html', {
        'form': form, 'item': item, 'titulo': 'Editar terminal' if item else 'Novo terminal',
        'voltar_url': reverse('TerminalPontoIndexView'),
    })


@login_required
@require_POST
def terminalDeleteAction(request, item_id):
    terminal = get_object_or_404(TerminalPonto, pk=item_id)
    try:
        terminal.delete()
    except IntegrityError:
        messages.error(request, 'O terminal tem colaboradores vinculados. Você pode desativá-lo.')
    else:
        messages.success(request, 'Terminal excluído com sucesso.')
    return redirect('TerminalPontoIndexView')


@login_required
@require_safe
def colaboradorIndexView(request):
    if 'client' not in request.GET:
        return selecionar_empresa(request, 'Colaboradores', 'TerminalPontoColaboradorIndexView')

    empresa = empresa_selecionada(request)
    return render(request, 'TerminalPonto/colaboradores.html', {
        'empresa': empresa,
        'data': colaboradores_empresa(empresa).select_related('jornada').prefetch_related('terminais').order_by('nome', 'codigo'),
        'tem_terminais': TerminalPonto.objects.filter(client=empresa).exists(),
    })


@login_required
@require_http_methods(['GET', 'POST'])
def colaboradorFormView(request, item_id=None):
    empresa = empresa_selecionada(request)
    item = (get_object_or_404(colaboradores_empresa(empresa), pk=item_id)
            if item_id is not None else TerminalPontoColaborador(client=empresa))
    form = TerminalPontoColaboradorForm(
        request.POST if request.method == 'POST' else None, request.FILES or None, instance=item, empresa=empresa,
    )
    voltar_url = empresa_url('TerminalPontoColaboradorIndexView', empresa)
    if request.method == 'POST' and form.is_valid():
        colaborador = form.save(commit=False)
        foto_antiga = colaborador.foto
        foto_nova = None
        upload = form.cleaned_data['foto_upload']
        try:
            if upload:
                extensao = '.jpg' if upload.read(3) == b'\xff\xd8\xff' else '.png'
                upload.seek(0)
                foto_nova = default_storage.save(f'{PASTA_FOTOS}{uuid4()}{extensao}', upload)
                colaborador.foto = foto_nova
            if item_id is None:
                colaborador.created_by = request.user.pk
            colaborador.updated_by = request.user.pk
            with transaction.atomic():
                colaborador.save()
                form.save_m2m()
        except IntegrityError:
            apagar_foto(foto_nova)
            form.add_error(None, 'Não foi possível salvar o colaborador. Confira a matrícula e os terminais selecionados.')
        except OSError:
            apagar_foto(foto_nova)
            form.add_error('foto_upload', 'Não foi possível salvar a foto.')
        else:
            if foto_nova:
                apagar_foto(foto_antiga)
            messages.success(request, 'Colaborador salvo com sucesso.')
            return redirect(voltar_url)

    return render(request, 'TerminalPonto/form.html', {
        'empresa': empresa, 'form': form, 'item': item, 'voltar_url': voltar_url,
        'titulo': 'Editar colaborador' if item_id is not None else 'Novo colaborador',
    })


@login_required
@require_http_methods(['GET', 'POST'])
def colaboradorDeleteAction(request, item_id):
    empresa = empresa_selecionada(request)
    voltar_url = empresa_url('TerminalPontoColaboradorIndexView', empresa)
    try:
        with transaction.atomic():
            colaboradores = colaboradores_empresa(empresa)
            if request.method == 'POST':
                colaboradores = colaboradores.select_for_update()
            colaborador = get_object_or_404(colaboradores, pk=item_id)
            tem_historico = (
                TerminalPontoMarcacao.objects.filter(colaborador=colaborador).exists()
                or TerminalPontoMarcacaoTratada.objects.filter(colaborador=colaborador).exists()
                or TerminalPontoAjuste.objects.filter(colaborador=colaborador).exists()
            )
            acao = 'arquivar' if tem_historico else 'excluir'
            if request.method == 'GET' or request.POST.get('confirmar') != acao:
                return render(request, 'TerminalPonto/confirmar_colaborador.html', {
                    'colaborador': colaborador, 'arquivar': tem_historico, 'acao': acao, 'voltar_url': voltar_url,
                })

            colaborador.terminais.clear()
            if tem_historico:
                colaborador.status = False
                colaborador.updated_by = request.user.pk
                colaborador.save(update_fields=['status', 'updated_by', 'updated_at'])
            else:
                colaborador.delete()
                transaction.on_commit(lambda: apagar_foto(colaborador.foto))
    except IntegrityError:
        messages.error(request, 'O cadastro recebeu novos vínculos. Abra a confirmação novamente.')
    else:
        messages.success(request, 'Colaborador arquivado.' if tem_historico else 'Colaborador excluído definitivamente.')
    return redirect(voltar_url)


@login_required
@require_safe
def colaboradorFotoView(request, item_id):
    empresa = empresa_selecionada(request)
    colaborador = get_object_or_404(colaboradores_empresa(empresa), pk=item_id)
    caminho = colaborador.foto or ''
    tipos = {'.jpg': 'image/jpeg', '.png': 'image/png'}
    tipo = tipos.get('.' + caminho.rsplit('.', 1)[-1])
    if not tipo:
        raise Http404
    partes = PurePosixPath(caminho).parts
    try:
        if caminho.startswith(PASTA_FOTOS):
            arquivo = default_storage.open(caminho, 'rb')
        elif (len(partes) == 7 and partes[:4] == ('backend', 'upload', 'terminal', 'ponto')
              and partes[5] == 'colaboradores' and '..' not in partes
              and '\\' not in caminho and ':' not in caminho):
            arquivo = (Path(settings.BASE_DIR) / Path(*partes)).open('rb')
        else:
            raise Http404
    except FileNotFoundError as erro:
        raise Http404 from erro
    resposta = FileResponse(arquivo, content_type=tipo)
    resposta['X-Content-Type-Options'] = 'nosniff'
    resposta['Cache-Control'] = 'private, no-store'
    return resposta


@login_required
@require_safe
def jornadaIndexView(request):
    if 'client' not in request.GET:
        return selecionar_empresa(request, 'Jornadas', 'TerminalPontoJornadaIndexView')

    empresa = empresa_selecionada(request)
    return render(request, 'TerminalPonto/jornadas.html', {
        'empresa': empresa,
        'data': TerminalPontoJornada.objects.filter(client=empresa).order_by('nome'),
    })



@login_required
@require_http_methods(['GET', 'POST'])
def jornadaFormView(request, item_id=None):
    empresa = empresa_selecionada(request)
    jornadas = TerminalPontoJornada.objects.filter(client=empresa)
    item = get_object_or_404(jornadas, pk=item_id) if item_id is not None else TerminalPontoJornada(client=empresa)
    voltar_url = empresa_url('TerminalPontoJornadaIndexView', empresa)
    form = TerminalPontoJornadaForm(request.POST if request.method == 'POST' else None, instance=item)
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                form.save()
        except IntegrityError:
            form.add_error(None, 'Não foi possível salvar a jornada. Confira se o nome já está em uso na empresa.')
        else:
            messages.success(request, 'Jornada salva com sucesso.')
            return redirect(voltar_url)

    return render(request, 'TerminalPonto/form.html', {
        'empresa': empresa, 'form': form, 'titulo': 'Editar jornada' if item_id is not None else 'Nova jornada',
        'voltar_url': voltar_url,
    })



@login_required
@require_POST
def jornadaDeleteAction(request, item_id):
    empresa = empresa_selecionada(request)
    jornada = get_object_or_404(TerminalPontoJornada, client=empresa, pk=item_id)
    try:
        jornada.delete()
    except IntegrityError:
        messages.error(request, 'A jornada tem vínculos. Você pode desativá-la.')
    else:
        messages.success(request, 'Jornada excluída com sucesso.')
    return redirect(empresa_url('TerminalPontoJornadaIndexView', empresa))



@login_required
@require_safe
def espelhoPontoView(request):
    if 'client' not in request.GET:
        return selecionar_empresa(request, 'Espelho de Ponto', 'EspelhoPontoReportView')

    empresa = empresa_selecionada(request)
    form = TerminalPontoEspelhoForm(request.GET if 'periodo' in request.GET or 'gerar' in request.GET else None, empresa=empresa)
    if 'gerar' in request.GET and form.is_valid():
        filtros = request.GET.copy()
        filtros.pop('gerar', None)
        dados = form.cleaned_data
        return render(request, 'TerminalPonto/espelho.html', {
            **dados,
            'empresa': empresa,
            'espelho': montar_espelho(empresa, dados['terminal'], dados['colaborador'], dados['inicio'], dados['fim']),
            'filtros': filtros.urlencode(),
        })

    return render(request, 'TerminalPonto/espelho_filtro.html', {
        'empresa': empresa, 'form': form, 'titulo': 'Espelho de Ponto', 'rota_filtro': 'EspelhoPontoReportView',
    })



def selecionar_empresa(request, secao, rota):
    empresas = Client.objects.annotate(total_terminais=Count('terminalponto')).order_by('razao_social', 'id')
    return render(request, 'TerminalPonto/empresas.html', {
        'empresas': empresas, 'secao': secao, 'rota_empresas': rota,
    })


def empresa_url(nome_rota, empresa, *args):
    return reverse(nome_rota, args=args) + '?' + urlencode({'client': empresa.pk})


def empresa_selecionada(request):
    try:
        codigo = int(request.GET['client'])
    except (KeyError, ValueError):
        raise Http404('Empresa inválida.')
    return get_object_or_404(Client, pk=codigo)


def colaboradores_empresa(empresa):
    return TerminalPontoColaborador.objects.filter(client=empresa).exclude(status=False, terminais__isnull=True)


def apagar_foto(caminho):
    if caminho and caminho.startswith(PASTA_FOTOS):
        try:
            default_storage.delete(caminho)
        except OSError:
            logger.exception('Falha ao remover foto de perfil do terminal de ponto.')
