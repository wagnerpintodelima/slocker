import json
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.utils import timezone

from backend.models import TerminalPontoHermesEmail
from backend.terminal_ponto_hermes import ESTADOS, detectar_falta_de_sinal


def enviar_alerta(config, alerta):
    mensagem = EmailMessage()
    mensagem['From'] = config['usuario']
    mensagem['To'] = 'wagnerdelima2@gmail.com'
    mensagem['Subject'] = 'Cartão Ponto | Alerta do WhatsApp'
    mensagem['Message-ID'] = '<hermes-alerta-{}@slock.com.br>'.format(alerta.pk)
    mensagem.set_content(
        '{} no terminal #{} ({}) em {}. Consulte o alerta no dashboard do sLocker.'.format(
            ESTADOS[alerta.estado], alerta.terminal_id, alerta.terminal.nome,
            alerta.criado_em.strftime('%d/%m/%Y às %H:%M'),
        ),
    )
    contexto = ssl.create_default_context()
    if config['seguranca'] == 'ssl':
        servidor = smtplib.SMTP_SSL(config['host'], config['porta'], timeout=10, context=contexto)
    elif config['seguranca'] == 'starttls':
        servidor = smtplib.SMTP(config['host'], config['porta'], timeout=10)
    else:
        raise ValueError('Use ssl ou starttls para o SMTP.')
    with servidor:
        if config['seguranca'] == 'starttls':
            servidor.starttls(context=contexto)
        servidor.login(config['usuario'], config['senha'])
        servidor.send_message(mensagem)


class Command(BaseCommand):
    help = 'Detecta falta de sinal do Hermes e envia os alertas pendentes por e-mail.'

    def add_arguments(self, parser):
        parser.add_argument('--smtp', type=Path, default=Path('/etc/slock/hermes-alerta-smtp.json'))

    def handle(self, *args, **options):
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_try_advisory_lock(%s, %s)', (7350, 501))
            if not cursor.fetchone()[0]:
                return
            try:
                detectar_falta_de_sinal(timezone.now())
                pendentes = list(TerminalPontoHermesEmail.objects.filter(
                    enviado_em__isnull=True,
                ).select_related('terminal').order_by('pk')[:20])
                if not pendentes:
                    return
                try:
                    config = json.loads(options['smtp'].read_text(encoding='utf-8'))
                    for alerta in pendentes:
                        enviar_alerta(config, alerta)
                        alerta.enviado_em = timezone.now()
                        alerta.save(update_fields=['enviado_em'])
                except (OSError, ValueError, KeyError, TypeError) as erro:
                    raise CommandError('E-mail do Hermes permanece pendente ({}).'.format(type(erro).__name__))
            finally:
                cursor.execute('SELECT pg_advisory_unlock(%s, %s)', (7350, 501))
