from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, F, Max, Q
from django.db.models.functions import TruncHour
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from django.utils import timezone
from backend.models import V2, Sensor, Tela, ViagemInstalacaoKitChild, AtronDevice, AtronDeviceRegister, Log, Call, Tecnico, AuthUser, PosVenda
from backend.models import AtronUpdate, TerminalPonto, TerminalPontoHermes, TerminalPontoTemperatura
from backend.terminal_ponto_hermes import ESTADOS
from datetime import datetime, timedelta
import re


@login_required
@require_GET
@never_cache
def gpsAtronDashboardView(request):
    if not request.user.is_staff:
        return JsonResponse({'erro': 'Acesso restrito.'}, status=403)

    agora = timezone.now()
    contatos = {
        '24h': Q(updated_at__gte=agora - timedelta(hours=24)),
        '7d': Q(updated_at__gte=agora - timedelta(days=7)),
        '30d': Q(updated_at__lt=agora - timedelta(days=30)) | Q(updated_at__isnull=True),
    }
    contato = request.GET.get('contato', '')
    cliente = request.GET.get('cliente', '')
    versao = request.GET.get('versao', '')
    if (contato and contato not in contatos
            or cliente and cliente != 'estoque' and not re.fullmatch(r'[0-9]{1,10}', cliente)
            or len(versao) > 30):
        return JsonResponse({'erro': 'Filtro inválido.'}, status=400)

    frota = AtronDevice.objects.filter(status=1)
    totais = frota.aggregate(
        ativos=Count('pk'), hoje=Count('pk', filter=contatos['24h']),
        semana=Count('pk', filter=contatos['7d']), antigos=Count('pk', filter=contatos['30d']),
    )
    versoes = list(frota.values('version_current').annotate(total=Count('pk')).order_by('-total', 'version_current'))
    publicada = AtronUpdate.objects.filter(status=1).order_by('-pk').values_list('version_current', flat=True).first()
    clientes = list(frota.exclude(automation__cliente_auten_id__isnull=True).values(
        'automation__cliente_auten_id', 'automation__cliente_auten__nome',
    ).order_by('automation__cliente_auten__nome', 'automation__cliente_auten_id').distinct())

    filtrados = frota
    if contato:
        filtrados = filtrados.filter(contatos[contato])
    if cliente == 'estoque':
        filtrados = filtrados.filter(automation__cliente_auten_id__isnull=True)
    elif cliente:
        filtrados = filtrados.filter(automation__cliente_auten_id=int(cliente))
    if versao:
        filtrados = filtrados.filter(version_current=versao)
    pagina = Paginator(filtrados.order_by(F('updated_at').desc(nulls_last=True), '-pk').values(
        'id', 'atron_device_register__device_number', 'automation__cliente_auten__nome',
        'version_current', 'updated_at',
    ), 15).get_page(request.GET.get('pagina'))
    itens = [
        {
            'gps': item['atron_device_register__device_number'] or '#{}'.format(item['id']),
            'cliente': item['automation__cliente_auten__nome'] or 'Estoque',
            'versao': item['version_current'],
            'ultimo_contato': epoch_milissegundos(item['updated_at']) if item['updated_at'] else None,
        }
        for item in pagina
    ]
    return JsonResponse({
        'totais': totais, 'versoes': versoes, 'publicada': publicada, 'clientes': clientes, 'itens': itens,
        'pagina': pagina.number, 'paginas': pagina.paginator.num_pages, 'total': pagina.paginator.count,
    })


@login_required
@require_GET
@never_cache
def temperaturasTerminaisView(request):
    if not request.user.is_staff:
        return JsonResponse({'erro': 'Acesso restrito.'}, status=403)
    periodo = request.GET.get('periodo', '24h')
    janelas = {'24h': 24, '7d': 7 * 24, '30d': 30 * 24}
    if periodo not in janelas:
        return JsonResponse({'erro': 'Período inválido.'}, status=400)
    terminais = list(TerminalPonto.objects.filter(
        status=True, pk__in=TerminalPontoTemperatura.objects.values('terminal_id'),
    ).order_by('nome', 'pk').values('id', 'nome', 'client__razao_social'))
    selecionado = request.GET.get('terminal')
    if selecionado is None:
        selecionado = terminais[0]['id'] if terminais else None
    else:
        selecionado = next((item['id'] for item in terminais if str(item['id']) == selecionado), None)
        if selecionado is None:
            return JsonResponse({'erro': 'Terminal não encontrado.'}, status=404)
    dados = {
        'terminais': terminais, 'terminal': selecionado, 'leituras': [], 'ultima': None,
        'agrupamento': 'leituras' if periodo == '24h' else 'maxima_horaria',
    }
    if selecionado is None:
        return JsonResponse(dados)

    leituras = TerminalPontoTemperatura.objects.filter(terminal_id=selecionado)
    agora = timezone.now()
    atual = leituras.order_by('-medido_em').values_list('medido_em', 'temperatura_millic').first()
    if atual:
        dados['ultima'] = {'x': epoch_milissegundos(atual[0]), 'y': atual[1] / 1000}
    no_periodo = leituras.filter(medido_em__range=(agora - timedelta(hours=janelas[periodo]), agora))
    if periodo == '24h':
        pontos = no_periodo.order_by('medido_em').values_list('medido_em', 'temperatura_millic')
        intervalo = 300000
    else:
        pontos = no_periodo.annotate(hora=TruncHour('medido_em')).values('hora').annotate(
            maxima=Max('temperatura_millic'),
        ).order_by('hora').values_list('hora', 'maxima')
        intervalo = 3600000
    anterior = None
    for medido_em, valor in pontos:
        instante = epoch_milissegundos(medido_em)
        if anterior is not None and instante - anterior > intervalo * 1.5:
            dados['leituras'].append({'x': anterior + intervalo, 'y': None})
        dados['leituras'].append({'x': instante, 'y': valor / 1000})
        anterior = instante
    return JsonResponse(dados)


@login_required
@require_GET
@never_cache
def alertasHermesView(request):
    if not request.user.is_staff:
        return JsonResponse({'alertas': []}, status=403)
    monitores = TerminalPontoHermes.objects.filter(terminal__status=True).exclude(
        incidente='',
    ).select_related('terminal').order_by('incidente_desde')
    return JsonResponse({'alertas': [
        {
            'terminal': monitor.terminal.nome,
            'estado': ESTADOS[monitor.incidente],
            'desde': monitor.incidente_desde.strftime('%d/%m/%Y às %H:%M'),
            'ultimo_sinal': monitor.ultimo_sinal.strftime('%d/%m/%Y às %H:%M'),
        }
        for monitor in monitores
    ]})

@login_required
def indexView(request):
    
    v2_in_store = V2.objects.filter(automation__cliente_auten__isnull=True).count()
    tela_in_store = Tela.objects.filter(automation__cliente_auten__isnull=True).count()
    sensor_in_store = Sensor.objects.filter(automation__cliente_auten__isnull=True).count()
    gps_in_store = AtronDevice.objects.filter(automation__cliente_auten__isnull=True, status=True).count()
    
    v2_reserva_tecnico = ViagemInstalacaoKitChild.objects.filter(v2__isnull=False, status=0).count()
    tela_reserva_tecnico = ViagemInstalacaoKitChild.objects.filter(tela__isnull=False, status=0).count()
    sensores_reserva_tecnico = ViagemInstalacaoKitChild.objects.filter(sensor__isnull=False, status=0).count()
    
    logs = Log.objects.all().order_by('-id')[:30]  # Pega os 10 primeiros, ordenados pelo ID descrescente
    
    posvendas_atrasadas = PosVenda.objects.filter(data_programada_ligacao__lt=datetime.now(), status=0)            
    
    if request.user.is_superuser:
        calls = Call.objects.exclude(status=1)
    else:
        auth_user = AuthUser.objects.get(id=request.user.id)
        tecnicoLogado = Tecnico.objects.get(user_auth=auth_user)
        calls = Call.objects.exclude(status=1).filter(tecnico=tecnicoLogado)
    
    context = {
        'v2_in_store': v2_in_store,
        'tela_in_store': tela_in_store,
        'sensor_in_store': sensor_in_store,
        'gps_in_store': gps_in_store,
        'v2_reserva_tecnico': v2_reserva_tecnico,
        'tela_reserva_tecnico': tela_reserva_tecnico,
        'sensores_reserva_tecnico': sensores_reserva_tecnico,
        'logs': logs,
        'calls': calls,
        'posvendas_atrasadas': posvendas_atrasadas
    }
    
    return render(request, 'Dashboard/index.html', context)


@login_required
def mapaAgroLineView(request):
    return render(request, 'Dashboard/mapaAgroLine.html')


@login_required
def mapaAgroLineDevicesAction(request):
    updated_since = datetime.now() - timedelta(hours=24)
    registers = (
        AtronDeviceRegister.objects
        .filter(status=0, updated_at__gte=updated_since)
        .exclude(lat__isnull=True)
        .exclude(lon__isnull=True)
        .exclude(lat='')
        .exclude(lon='')
        .order_by('-updated_at')
    )

    def parse_coordinate(value):
        if value is None:
            return None

        match = re.search(r'-?\d+(?:[,.]\d+)?', str(value))
        if not match:
            return None

        try:
            return float(match.group(0).replace(',', '.'))
        except ValueError:
            return None

    devices = []
    skipped = []
    for register in registers:
        latitude = parse_coordinate(register.lat)
        longitude = parse_coordinate(register.lon)

        if latitude is None or longitude is None:
            skipped.append({
                'id': register.id,
                'device_number': register.device_number,
                'lat': register.lat,
                'lon': register.lon,
            })
            continue

        devices.append({
            'id': register.id,
            'device_number': register.device_number,
            'version_current': register.version_current,
            'latitude': latitude,
            'longitude': longitude,
            'satellites': register.satellites,
            'updated_at': register.updated_at.strftime('%d/%m/%Y %H:%M:%S') if register.updated_at else '',
        })

    return JsonResponse({
        'status': 200,
        'updated_at': datetime.now().strftime('%d/%m/%Y %H:%M:%S'),
        'total_found': registers.count(),
        'total_skipped': len(skipped),
        'skipped': skipped,
        'devices': devices,
    })


def epoch_milissegundos(instante):
    if timezone.is_naive(instante):
        instante = timezone.make_aware(instante)
    return int(instante.timestamp() * 1000)
