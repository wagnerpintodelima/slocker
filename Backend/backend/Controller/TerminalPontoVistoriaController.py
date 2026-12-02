from datetime import time
from pathlib import Path
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.paginator import Paginator
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from backend.Controller.TerminalPontoController import empresa_selecionada, selecionar_empresa
from backend.models import TerminalPontoMarcacao
from backend.terminal_ponto_forms import TerminalPontoEspelhoForm
from backend.terminal_ponto_tratamento import instante_local


TITULO = 'Vistoria de Fotos do Ponto'
ROTA = 'TerminalPontoVistoriaView'


@login_required
@user_passes_test(lambda usuario: usuario.is_staff)
@require_safe
@never_cache
def vistoriaView(request):
    if 'client' not in request.GET:
        return selecionar_empresa(request, TITULO, ROTA)

    empresa = empresa_selecionada(request)
    form = TerminalPontoEspelhoForm(
        request.GET if 'periodo' in request.GET or 'gerar' in request.GET else None,
        empresa=empresa,
    )
    if 'gerar' not in request.GET or not form.is_valid():
        return render(request, 'TerminalPonto/espelho_filtro.html', {
            'empresa': empresa, 'form': form, 'titulo': TITULO, 'rota_filtro': ROTA,
        })

    dados = form.cleaned_data
    marcacoes = marcacoes_empresa(empresa).filter(marcado_em__range=(
        instante_local(dados['inicio'], time.min), instante_local(dados['fim'], time.max),
    ))
    if dados['terminal']:
        marcacoes = marcacoes.filter(terminal=dados['terminal'])
    if dados['colaborador']:
        marcacoes = marcacoes.filter(colaborador__in=dados['colaborador'])
    pagina = Paginator(marcacoes.select_related(
        'colaborador', 'terminal', 'terminalpontomarcacaotratada',
    ).order_by('-marcado_em', '-pk'), 24).get_page(request.GET.get('pagina'))
    fotos = []
    for item in pagina:
        tratada = getattr(item, 'terminalpontomarcacaotratada', None)
        situacao = (
            'Sem tratamento' if tratada is None else
            'Considerada' if tratada.considerada else 'Desconsiderada'
        )
        url = ''
        if caminho_foto(item):
            url = reverse('TerminalPontoVistoriaFotoView', args=[item.pk]) + '?' + urlencode({'client': empresa.pk})
        fotos.append({'item': item, 'url': url, 'situacao': situacao})

    parametros = request.GET.copy()
    parametros.pop('pagina', None)
    query_paginas = parametros.urlencode()
    parametros.pop('gerar', None)
    return render(request, 'TerminalPonto/vistoria.html', {
        'empresa': empresa, 'pagina': pagina, 'fotos': fotos, 'query_paginas': query_paginas,
        'filtros': parametros.urlencode(), 'inicio': dados['inicio'], 'fim': dados['fim'],
    })


@login_required
@user_passes_test(lambda usuario: usuario.is_staff)
@require_safe
@never_cache
def vistoriaFotoView(request, item_id):
    empresa = empresa_selecionada(request)
    item = get_object_or_404(marcacoes_empresa(empresa), pk=item_id)
    caminho = caminho_foto(item)
    if caminho is None:
        raise Http404('Foto indisponível.')
    try:
        arquivo = caminho.open('rb')
    except OSError as erro:
        raise Http404('Foto indisponível.') from erro
    resposta = FileResponse(arquivo, content_type='image/jpeg')
    resposta['X-Content-Type-Options'] = 'nosniff'
    return resposta


def marcacoes_empresa(empresa):
    return TerminalPontoMarcacao.objects.filter(terminal__client=empresa, colaborador__client=empresa)


def caminho_foto(item):
    relativo = Path(item.foto)
    prefixo = Path('backend/upload/terminal/ponto')
    if relativo.parts[:len(prefixo.parts)] != prefixo.parts or relativo.name != '{}.jpg'.format(item.uuid):
        return None
    try:
        raiz = (Path(settings.BASE_DIR) / prefixo).resolve()
        caminho = (Path(settings.BASE_DIR) / relativo).resolve()
        caminho.relative_to(raiz)
        if caminho.is_file():
            return caminho
    except (OSError, RuntimeError, ValueError):
        return None
    return None
