from pathlib import Path
from urllib.parse import quote

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponse
from django.views.decorators.http import require_safe


@require_safe
def imagemCadastroView(request, pasta, nome):
    publica = pasta == 'produto'
    if not publica and not request.user.is_authenticated:
        return HttpResponse(status=403)

    raiz = Path(settings.MEDIA_ROOT).resolve() / 'backend' / 'upload'
    diretorio = raiz / pasta
    caminho = diretorio / nome
    if caminho.resolve() != caminho:
        raise Http404

    try:
        arquivo = caminho.open('rb')
    except (FileNotFoundError, IsADirectoryError) as erro:
        raise Http404 from erro

    with arquivo:
        tipo = tipo_imagem(arquivo.read(16))
        if not tipo:
            raise Http404
        if request.META.get('HTTP_X_SLOCKER_NGINX_MEDIA') == '1':
            resposta = HttpResponse(content_type=tipo)
            resposta['X-Accel-Redirect'] = '/_slocker_imagens/' + quote(pasta + '/' + nome)
        else:
            resposta = FileResponse(caminho.open('rb'), content_type=tipo)

    if not publica:
        resposta['Cache-Control'] = 'private, no-store'
    resposta['X-Content-Type-Options'] = 'nosniff'
    return resposta


def tipo_imagem(cabecalho):
    if cabecalho.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if cabecalho.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if cabecalho.startswith((b'GIF87a', b'GIF89a')):
        return 'image/gif'
    if cabecalho.startswith(b'RIFF') and cabecalho[8:12] == b'WEBP':
        return 'image/webp'
    if cabecalho.startswith(b'BM'):
        return 'image/bmp'
    if cabecalho.startswith(b'\x00\x00\x01\x00'):
        return 'image/x-icon'
    if cabecalho[4:12] in (b'ftypavif', b'ftypavis'):
        return 'image/avif'
