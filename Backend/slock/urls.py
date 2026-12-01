"""slock URL Configuration

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/3.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include, re_path
from django.views.generic import RedirectView
from django.conf import settings
from django.conf.urls.static import static
from django.contrib.staticfiles.urls import staticfiles_urlpatterns
from backend.Controller import AutomationController
from backend.Controller.ImagemCadastroController import imagemCadastroView

urlpatterns = [
    re_path(
        r'^media/backend/upload/(?P<pasta>produto|client|company|carro|maquina|user_app|tecnico(?:/auten)?|'
        r'viagem(?:/instalacao)?|ordem/producao)/(?P<nome>[A-Za-z0-9_.@+\-]+\.(?i:png|jpg|jpeg|gif|webp|bmp|ico|avif))$',
        imagemCadastroView, name='ImagemCadastroView',
    ),
    path('', RedirectView.as_view(url='/gestao/login/', permanent=False), name='rootRedirect'),
    path('admin/', admin.site.urls),
    path('api/', include('backend.urlsAPI')),
    path('gestao/', include('backend.urls')),
    path('terminal/ponto/', include('backend.urlsTerminalPontoAPI')),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

urlpatterns += staticfiles_urlpatterns()
