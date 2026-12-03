from calendar import monthrange
from datetime import datetime, timedelta

from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from backend.models import TerminalPonto, TerminalPontoCalendario, TerminalPontoColaborador, TerminalPontoMarcacao
from backend.models import TerminalPontoJornada
from backend.terminal_ponto_telefone import normalizar_telefone


class CampoEmpresa(forms.ModelChoiceField):
    def label_from_instance(self, empresa):
        return empresa.razao_social


class CampoTerminal(forms.ModelChoiceField):
    def label_from_instance(self, terminal):
        return terminal.nome


class SeletorColaboradorEspelho(forms.CheckboxSelectMultiple):
    def optgroups(self, name, value, attrs=None):
        self.terminais_por_colaborador = {
            str(pessoa.pk): ' '.join(str(terminal.pk) for terminal in pessoa.terminais.all())
            for pessoa in self.choices.queryset
        }
        return super().optgroups(name, value, attrs)

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        opcao = super().create_option(name, value, label, selected, index, subindex, attrs)
        opcao['attrs']['data-terminais'] = self.terminais_por_colaborador.get(str(value), '')
        return opcao


class CampoColaboradorEspelho(forms.ModelMultipleChoiceField):
    def label_from_instance(self, colaborador):
        return f'{colaborador.nome} · #{colaborador.codigo}'


class TerminalPontoEspelhoForm(forms.Form):
    terminal = CampoTerminal(
        queryset=TerminalPonto.objects.none(), required=False,
        empty_label='Todos os terminais', widget=forms.Select(attrs={'class': 'form-select'}),
    )
    colaborador = CampoColaboradorEspelho(
        queryset=TerminalPontoColaborador.objects.none(), required=False,
        label='Colaboradores', widget=SeletorColaboradorEspelho(attrs={'class': 'form-check-input'}),
        help_text='Deixe vazio para incluir todos os colaboradores do filtro.',
    )
    periodo = forms.ChoiceField(
        label='Período', initial='mes_atual',
        choices=(('mes_atual', 'Mês atual'), ('mes_passado', 'Mês passado'), ('personalizado', 'Personalizado')),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    inicio = forms.DateField(
        label='Data inicial', required=False,
        widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date', 'class': 'form-control'}),
    )
    fim = forms.DateField(
        label='Data final', required=False,
        widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date', 'class': 'form-control'}),
    )

    def __init__(self, *args, empresa, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['terminal'].queryset = TerminalPonto.objects.filter(client=empresa).order_by('nome', 'pk')
        self.fields['colaborador'].queryset = TerminalPontoColaborador.objects.filter(client=empresa).prefetch_related(
            'terminais',
        ).order_by('nome', 'codigo')

    def clean(self):
        dados = super().clean()
        terminal, colaboradores = dados.get('terminal'), dados.get('colaborador')
        if terminal and colaboradores and any(
            terminal not in pessoa.terminais.all() for pessoa in colaboradores
        ):
            self.add_error('colaborador', 'Selecione apenas colaboradores vinculados a este terminal.')

        periodo = dados.get('periodo')
        if periodo in ('mes_atual', 'mes_passado'):
            mes = datetime.now(timezone.get_current_timezone()).date().replace(day=1)
            if periodo == 'mes_passado':
                mes = (mes - timedelta(days=1)).replace(day=1)
            dados['inicio'] = mes
            dados['fim'] = mes.replace(day=monthrange(mes.year, mes.month)[1])
        elif periodo == 'personalizado':
            inicio, fim = dados.get('inicio'), dados.get('fim')
            for campo in ('inicio', 'fim'):
                if campo not in self.errors and not dados.get(campo):
                    self.add_error(campo, 'Informe a data.')
            if inicio and fim and inicio > fim:
                self.add_error('fim', 'A data final deve ser igual ou posterior à data inicial.')
        return dados


class CampoTerminais(forms.ModelMultipleChoiceField):
    def label_from_instance(self, terminal):
        return terminal.nome


class TerminalPontoCalendarioForm(forms.ModelForm):
    jornada_prevista = forms.TypedChoiceField(
        label='Jornada neste dia',
        choices=(('1', 'Prevista'), ('0', 'Dispensada')),
        coerce=lambda valor: valor == '1',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    class Meta:
        model = TerminalPontoCalendario
        fields = ('data', 'descricao', 'tipo', 'jornada_prevista', 'justificativa')
        labels = {'descricao': 'Descrição'}
        widgets = {
            'data': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date', 'class': 'form-control'}),
            'descricao': forms.TextInput(attrs={'class': 'form-control'}),
            'tipo': forms.Select(attrs={'class': 'form-select'}),
            'justificativa': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.initial['jornada_prevista'] = '1' if self.instance.jornada_prevista else '0'
        else:
            self.initial.setdefault('jornada_prevista', '0')

    def clean_data(self):
        data = self.cleaned_data['data']
        existentes = TerminalPontoCalendario.objects.filter(client_id=self.instance.client_id, data=data)
        if existentes.exclude(pk=self.instance.pk).exists():
            raise ValidationError('Já existe uma configuração para esta data na empresa. Edite o dia pelo calendário.')
        return data

    def clean(self):
        dados = super().clean()
        tipo = dados.get('tipo')
        prevista = dados.get('jornada_prevista')
        if tipo == TerminalPontoCalendario.TRABALHO and prevista is False:
            self.add_error('jornada_prevista', 'Selecione Prevista para um dia de trabalho.')
        if tipo == TerminalPontoCalendario.FOLGA and prevista is True:
            self.add_error('jornada_prevista', 'Selecione Dispensada para uma folga da empresa.')
        return dados


class CampoJornada(forms.ModelChoiceField):
    def label_from_instance(self, jornada):
        if jornada.status:
            return jornada.nome
        return f'{jornada.nome} (inativa)'


class TerminalPontoJornadaForm(forms.ModelForm):
    class Meta:
        model = TerminalPontoJornada
        fields = ('nome', 'entrada', 'saida_almoco', 'retorno_almoco', 'saida', 'status')
        labels = {
            'entrada': 'Entrada', 'saida_almoco': 'Saída para almoço',
            'retorno_almoco': 'Retorno do almoço', 'saida': 'Saída', 'status': 'Ativa',
        }
        widgets = {
            'nome': forms.TextInput(attrs={'class': 'form-control'}),
            **{
                campo: forms.TimeInput(format='%H:%M', attrs={'type': 'time', 'class': 'form-control'})
                for campo in ('entrada', 'saida_almoco', 'retorno_almoco', 'saida')
            },
            'status': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
        help_texts = {'saida_almoco': 'Para jornada sem intervalo, deixe os dois horários de almoço vazios.'}

    def clean_nome(self):
        nome = self.cleaned_data['nome']
        outras = TerminalPontoJornada.objects.filter(client_id=self.instance.client_id, nome=nome)
        if outras.exclude(pk=self.instance.pk).exists():
            raise ValidationError('Já existe uma jornada com esse nome nesta empresa.')
        return nome

    def clean(self):
        dados = super().clean()
        entrada, almoco, retorno, saida = (
            dados.get(campo) for campo in ('entrada', 'saida_almoco', 'retorno_almoco', 'saida')
        )
        if entrada is not None and saida is not None and entrada >= saida:
            self.add_error('saida', 'A saída deve ser posterior à entrada no mesmo dia.')
        if (almoco is None) != (retorno is None):
            self.add_error('retorno_almoco' if retorno is None else 'saida_almoco', 'Informe os dois horários do almoço.')
        elif all(horario is not None for horario in (entrada, almoco, retorno, saida)):
            if not entrada < almoco < retorno < saida:
                self.add_error('saida_almoco', 'O intervalo deve ficar entre a entrada e a saída, com retorno após a saída para almoço.')
        return dados


class TerminalPontoForm(forms.ModelForm):
    class Meta:
        model = TerminalPonto
        fields = ('client', 'nome', 'status')
        labels = {'client': 'Empresa', 'status': 'Ativo'}
        field_classes = {'client': CampoEmpresa}
        widgets = {
            'client': forms.Select(attrs={'class': 'form-select'}),
            'nome': forms.TextInput(attrs={'class': 'form-control'}),
            'status': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['client'].queryset = self.fields['client'].queryset.order_by('razao_social')
        self.fields['status'].initial = True if not self.instance.pk else bool(self.instance.status)

    def clean_client(self):
        empresa = self.cleaned_data['client']
        if (self.instance.pk and self.instance.client_id != empresa.pk
                and (self.instance.colaboradores.exists()
                     or TerminalPontoMarcacao.objects.filter(terminal=self.instance).exists())):
            raise ValidationError('Um terminal com colaboradores vinculados ou marcações não pode trocar de empresa.')
        return empresa


class TerminalPontoColaboradorForm(forms.ModelForm):
    terminais = CampoTerminais(
        queryset=TerminalPonto.objects.none(), label='Terminais', widget=forms.CheckboxSelectMultiple,
    )
    telefone = forms.CharField(required=False, max_length=32, widget=forms.TextInput(
        attrs={'type': 'tel', 'class': 'form-control', 'autocomplete': 'tel'},
    ))
    foto_upload = forms.FileField(
        label='Foto de perfil', required=False,
        widget=forms.ClearableFileInput(attrs={'accept': 'image/jpeg,image/png', 'class': 'form-control'}),
        help_text='JPG ou PNG, até 5 MB.',
    )

    class Meta:
        model = TerminalPontoColaborador
        fields = ('terminais', 'codigo', 'nome', 'email', 'telefone', 'jornada', 'foto_upload', 'status')
        labels = {'codigo': 'Matrícula', 'status': 'Ativo'}
        field_classes = {'jornada': CampoJornada}
        widgets = {
            'codigo': forms.TextInput(attrs={'class': 'form-control'}),
            'nome': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'jornada': forms.Select(attrs={'class': 'form-select'}),
            'status': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def __init__(self, *args, empresa, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['terminais'].queryset = TerminalPonto.objects.filter(client=empresa).order_by('nome')
        self.fields['jornada'].empty_label = 'Sem jornada'
        self.fields['jornada'].queryset = TerminalPontoJornada.objects.filter(client=empresa).filter(
            Q(status=True) | Q(pk=self.instance.jornada_id)
        ).order_by('nome')

    def clean_codigo(self):
        codigo = self.cleaned_data['codigo']
        outros = TerminalPontoColaborador.objects.filter(client_id=self.instance.client_id, codigo=codigo)
        if outros.exclude(pk=self.instance.pk).exists():
            raise ValidationError('Já existe um colaborador com essa matrícula na empresa.')
        return codigo

    def clean_telefone(self):
        try:
            return normalizar_telefone(self.cleaned_data['telefone'])
        except ValueError as erro:
            raise ValidationError(str(erro)) from erro

    def clean_foto_upload(self):
        arquivo = self.cleaned_data['foto_upload']
        if arquivo is None:
            return None
        if arquivo.size > 5 * 1024 * 1024:
            raise ValidationError('A foto deve ter até 5 MB.')
        assinatura = arquivo.read(8)
        arquivo.seek(0)
        if assinatura.startswith(b'\xff\xd8\xff') or assinatura == b'\x89PNG\r\n\x1a\n':
            return arquivo
        raise ValidationError('Selecione uma foto em JPG ou PNG.')
