from urllib.parse import urlencode

from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.urls import reverse

from backend.models import Client


GRUPO = 'Cartão Ponto - Demonstração'
EMPRESA = 'Empresa Demonstração Ponto'
INICIO = 'TerminalPontoColaboradorIndexView'
ROTAS = frozenset({
    INICIO, 'TerminalPontoColaboradorNewView', 'TerminalPontoColaboradorEditView',
    'TerminalPontoColaboradorDeleteAction', 'TerminalPontoColaboradorFotoView',
    'TerminalPontoJornadaIndexView', 'TerminalPontoJornadaNewView', 'TerminalPontoJornadaEditView',
    'TerminalPontoJornadaDeleteAction', 'TerminalPontoCalendarioIndexView', 'TerminalPontoCalendarioNewView',
    'TerminalPontoCalendarioEditView', 'TerminalPontoCalendarioDeleteAction',
    'EspelhoPontoReportView', 'TerminalPontoVistoriaView', 'TerminalPontoVistoriaFotoView',
    'TerminalPontoAjusteView',
})


class PontoDemonstracaoMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if not request.user.is_authenticated or not request.user.groups.filter(name=GRUPO).exists():
            return None
        request.ponto_demonstracao = True
        rota = request.resolver_match.url_name
        # A rota de logout continua disponível mesmo se a empresa for desativada.
        if rota in {'logoutAction', 'pontoDemonstracaoLogout'}:
            return None
        if rota not in ROTAS and rota not in {'indexView', 'rootRedirect', 'loginView'}:
            raise PermissionDenied
        try:
            empresa = Client.objects.only('id').get(razao_social=EMPRESA, nome_fantasia=EMPRESA, status=True)
        except (Client.DoesNotExist, Client.MultipleObjectsReturned):
            raise PermissionDenied
        request.ponto_demonstracao_empresa = empresa.pk
        if rota in {'indexView', 'rootRedirect', 'loginView'}:
            return redirect(reverse(INICIO) + '?' + urlencode({'client': empresa.pk}))
        valores = request.GET.getlist('client')
        if not valores and request.method in {'GET', 'HEAD'}:
            parametros = request.GET.copy()
            parametros['client'] = empresa.pk
            return redirect(request.path + '?' + parametros.urlencode())
        if valores != [str(empresa.pk)]:
            raise PermissionDenied
        return None
