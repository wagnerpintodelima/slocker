"""Inicia o painel completo no servidor HTTP local de desenvolvimento."""

import os

from django.core.management import execute_from_command_line


if __name__ == "__main__":
    os.environ["DJANGO_SETTINGS_MODULE"] = "slock.settings_terminal_ponto_local"
    execute_from_command_line(["manage.py", "runserver", "0.0.0.0:8010", "--noreload"])
