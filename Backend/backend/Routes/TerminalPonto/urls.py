from django.urls import path

from backend.Controller import TerminalPontoController as ponto
from backend.Controller.TerminalPontoAjusteController import ajustePontoView


urlpatterns = [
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
    path('ajustes/', ajustePontoView, name='TerminalPontoAjusteView'),
]
