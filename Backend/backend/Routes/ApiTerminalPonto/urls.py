from django.urls import path
from backend.Controller import ApiTerminalPontoController as api

urlpatterns = [
    path('new', api.new, name="ApiTerminalPontoNew"),
    path('show', api.showHash, name="ApiTerminalPontoShowHash"),
    path('colaboradores', api.colaboradores, name="ApiTerminalPontoColaboradores"),
    path('hermes/status', api.hermesStatus, name="ApiTerminalPontoHermesStatus"),
]
