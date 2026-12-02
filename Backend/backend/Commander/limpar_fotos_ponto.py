"""Aplica os limites semanais de armazenamento das fotos de batidas."""

import argparse
from collections import defaultdict
import json
from pathlib import Path

from django.conf import settings
from django.utils.html import format_html


AVISO = 250_000_000
LIMITE = 500_000_000
META = 400_000_000
PASTA = Path('backend/upload/terminal/ponto')
TITULO_LOG = 'Terminal Ponto'


def fotos_por_empresa(base):
    from backend.models import TerminalPontoMarcacao

    raiz = base / PASTA
    por_empresa = defaultdict(list)
    if not raiz.is_dir() or raiz.resolve() != raiz:
        return por_empresa

    marcas = TerminalPontoMarcacao.objects.filter(foto__startswith=PASTA.as_posix() + '/')
    registros = marcas.order_by('marcado_em', 'id').values_list(
        'terminal__client_id', 'colaborador__client_id', 'uuid', 'foto',
    )
    for empresa, empresa_colaborador, uuid, foto in registros.iterator(chunk_size=2000):
        relativo = Path(foto)
        if (
            empresa != empresa_colaborador
            or relativo.parts[:len(PASTA.parts)] != PASTA.parts
            or len(relativo.parts) != len(PASTA.parts) + 3
            or '..' in relativo.parts
            or relativo.parent.name != 'registros'
            or relativo.name != '{}.jpg'.format(uuid)
        ):
            continue
        caminho = base / relativo
        try:
            if caminho.resolve() == caminho and caminho.is_file():
                por_empresa[empresa].append((caminho, caminho.stat().st_size))
        except FileNotFoundError:
            continue
    return por_empresa


def aplicar_limites(por_empresa, avisadas, simulacao, log):
    atualizadas = set()
    erros_totais = 0
    for empresa, fotos in sorted(por_empresa.items()):
        total = sum(tamanho for _, tamanho in fotos)
        if total < AVISO:
            continue
        atualizadas.add(empresa)
        if total <= LIMITE:
            descricao = 'Empresa #{} · {:.2f} MB em {} fotos de batidas'.format(empresa, total / 1e6, len(fotos))
            if empresa not in avisadas or simulacao:
                log('ARMAZENAMENTO DE FOTOS', descricao, 2)
            continue

        restante = total
        removidas = erros = 0
        for caminho, tamanho in fotos:
            if restante <= META:
                break
            if not simulacao:
                try:
                    caminho.unlink()
                except FileNotFoundError:
                    restante -= tamanho
                    continue
                except OSError:
                    erros += 1
                    continue
            restante -= tamanho
            removidas += 1
        erros_totais += erros
        descricao = 'Empresa #{} · {} fotos · {:.2f} MB liberados · {:.2f} MB restantes · {} falhas'.format(
            empresa, removidas, (total - restante) / 1e6, restante / 1e6, erros,
        )
        log('LIMPEZA DE FOTOS', descricao, 2 if erros else 1)

    return atualizadas, erros_totais


def main():
    import django

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--simulacao', action='store_true')
    parser.add_argument('--estado', type=Path, default=Path.home() / '.slock-fotos-ponto.json')
    args = parser.parse_args()
    django.setup()

    from backend.Controller.BaseController import doLog

    def registrar(evento, descricao, nivel):
        if args.simulacao:
            print('[simulação] {} · {}'.format(evento, descricao))
        else:
            doLog(TITULO_LOG, format_html('<b>{}</b> · {}', evento, descricao), nivel)

    avisadas = set(json.loads(args.estado.read_text(encoding='utf-8'))) if args.estado.exists() else set()
    fotos = fotos_por_empresa(Path(settings.BASE_DIR).resolve())
    if args.simulacao:
        for empresa, arquivos in sorted(fotos.items()):
            print('Empresa #{} · {} fotos · {:.2f} MB'.format(
                empresa, len(arquivos), sum(tamanho for _, tamanho in arquivos) / 1e6,
            ))
        print('{} empresa(s) com fotos vinculadas'.format(len(fotos)))
    atualizadas, erros = aplicar_limites(fotos, avisadas, args.simulacao, registrar)
    if not args.simulacao and atualizadas != avisadas:
        temporario = args.estado.with_suffix('.tmp')
        temporario.write_text(json.dumps(sorted(atualizadas)), encoding='utf-8')
        temporario.replace(args.estado)
    return int(bool(erros))


if __name__ == '__main__':
    raise SystemExit(main())
