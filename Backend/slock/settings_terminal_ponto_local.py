"""Configuração local do painel completo do Slocker."""

from .settings import *  # noqa: F401,F403


DEBUG = True
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "192.168.1.100"]
SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
LOGIN_URL = "loginView"
LOGIN_REDIRECT_URL = "indexView"

# O GET de teste expõe apenas o hash deste ambiente local.
SECRET_KEY = "slocker-debug-local"
SECRET_KEY_SMX = "terminal-ponto-debug"
TERMINAL_PONTO_DEBUG_HASH = True
