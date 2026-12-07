from django.urls import path

from backend.Controller import TerminalPontoController as ponto
from backend.Controller.TerminalPontoAjusteController import ajustePontoView
from backend.Controller import TerminalPontoCalendarioController as calendario
from backend.Controller import TerminalPontoVistoriaController as vistoria
from backend.Controller.LoginController import logout_view


urlpatterns = [
    path('demonstracao/sair/', logout_view, name='pontoDemonstracaoLogout'),
    path('terminal/', ponto.terminalIndexView, name='TerminalPontoIndexView'),
    path('terminal/new', ponto.terminalFormView, name='TerminalPontoNewView'),
    path('terminal/edit/<int:item_id>', ponto.terminalFormView, name='TerminalPontoEditView'),
    path('terminal/delete/<int:item_id>', ponto.terminalDeleteAction, name='TerminalPontoDeleteAction'),
    path('colaboradores/', ponto.colaboradorIndexView, name='TerminalPontoColaboradorIndexView'),
    path('colaboradores/new', ponto.colaboradorFormView, name='TerminalPontoColaboradorNewView'),
    path('colaboradores/edit/<int:item_id>', ponto.colaboradorFormView, name='TerminalPontoColaboradorEditView'),
    path('colaboradores/delete/<int:item_id>', ponto.colaboradorDeleteAction, name='TerminalPontoColaboradorDeleteAction'),
    path('colaboradores/foto/<int:item_id>', ponto.colaboradorFotoView, name='TerminalPontoColaboradorFotoView'),
    path('jornadas/', ponto.jornadaIndexView, name='TerminalPontoJornadaIndexView'),
    path('jornadas/new', ponto.jornadaFormView, name='TerminalPontoJornadaNewView'),
    path('jornadas/edit/<int:item_id>', ponto.jornadaFormView, name='TerminalPontoJornadaEditView'),
    path('jornadas/delete/<int:item_id>', ponto.jornadaDeleteAction, name='TerminalPontoJornadaDeleteAction'),
    path('relatorios/espelho/', ponto.espelhoPontoView, name='EspelhoPontoReportView'),
    path('relatorios/vistoria/', vistoria.vistoriaView, name='TerminalPontoVistoriaView'),
    path('relatorios/vistoria/foto/<int:item_id>', vistoria.vistoriaFotoView, name='TerminalPontoVistoriaFotoView'),
    path('ajustes/', ajustePontoView, name='TerminalPontoAjusteView'),
    path('calendario/', calendario.calendarioIndexView, name='TerminalPontoCalendarioIndexView'),
    path('calendario/new', calendario.calendarioFormView, name='TerminalPontoCalendarioNewView'),
    path('calendario/edit/<int:item_id>', calendario.calendarioFormView, name='TerminalPontoCalendarioEditView'),
    path('calendario/delete/<int:item_id>', calendario.calendarioDeleteAction, name='TerminalPontoCalendarioDeleteAction'),
]
