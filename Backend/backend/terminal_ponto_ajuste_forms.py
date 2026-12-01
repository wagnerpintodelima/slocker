from django import forms
from django.utils import timezone

from backend.models import TerminalPontoAjuste as Ajuste
from backend.models import TerminalPontoColaborador, TerminalPontoMarcacaoTratada as Tratada


class CampoColaborador(forms.ModelChoiceField):
    def label_from_instance(self, pessoa):
        return f'{pessoa.nome} · #{pessoa.codigo}'


class CampoMarcacao(forms.ModelChoiceField):
    def label_from_instance(self, marcacao):
        origem = 'Original' if marcacao.original_id else 'Manual'
        situacao = ' · Desconsiderada' if not marcacao.considerada else ''
        return f'{marcacao.marcado_em:%H:%M:%S} · {origem}{situacao}'


class CampoAusencia(forms.ModelChoiceField):
    def label_from_instance(self, ausencia):
        return f'{ausencia.inicio_ausencia:%d/%m/%Y} a {ausencia.fim_ausencia:%d/%m/%Y}'


class FiltroAjusteForm(forms.Form):
    colaborador = CampoColaborador(
        queryset=TerminalPontoColaborador.objects.none(), widget=forms.Select(attrs={'class': 'form-select'}),
    )
    dia = forms.DateField(
        widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date', 'class': 'form-control'}),
    )

    def __init__(self, *args, empresa, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['colaborador'].queryset = TerminalPontoColaborador.objects.filter(client=empresa).order_by('nome', 'codigo')


class AjustePontoForm(forms.Form):
    SAIDA_JUSTIFICADA = 'saida_justificada'

    acao = forms.ChoiceField(
        choices=Ajuste.ACOES + ((SAIDA_JUSTIFICADA, "Saída justificada"),), label='Ação', widget=forms.Select(attrs={'class': 'form-select'}),
    )
    marcacao = CampoMarcacao(
        queryset=Tratada.objects.none(), required=False, label='Batida',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    horario = forms.TimeField(
        required=False, label='Horário a incluir', widget=forms.TimeInput(attrs={'type': 'time', 'class': 'form-control'}),
    )
    fim_ausencia = forms.DateField(
        required=False, label='Último dia da ausência',
        widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date', 'class': 'form-control'}),
    )
    ausencia = CampoAusencia(
        queryset=Ajuste.objects.none(), required=False, label='Ausência a revogar',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    intervalo = forms.ChoiceField(
        required=False, label='Saída e retorno', widget=forms.Select(attrs={'class': 'form-select'}),
    )
    com_abono = forms.ChoiceField(
        required=False, label='Tratamento das horas', initial='nao',
        choices=(('nao', 'Sem abono'), ('sim', 'Com abono')),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    minutos_abonados = forms.IntegerField(
        required=False, min_value=1, label='Minutos abonados',
        widget=forms.NumberInput(attrs={'class': 'form-control'}),
    )
    justificativa = forms.CharField(
        max_length=1000, widget=forms.Textarea(attrs={'rows': 2, 'class': 'form-control'}),
    )

    def __init__(self, *args, dia, marcacoes, ausencias, intervalos, **kwargs):
        super().__init__(*args, **kwargs)
        self.dia = dia
        self.fields['marcacao'].queryset = marcacoes
        self.fields['ausencia'].queryset = ausencias
        self.fields['fim_ausencia'].initial = dia
        self.duracoes = {}
        escolhas = [('', 'Selecione a saída e o retorno')]
        for saida, retorno in intervalos:
            chave = f'{saida.pk}:{retorno.pk}'
            inicio, fim = saida.marcado_em, retorno.marcado_em
            self.duracoes[chave] = int((fim - inicio).total_seconds() // 60)
            if timezone.is_aware(inicio):
                inicio, fim = timezone.localtime(inicio), timezone.localtime(fim)
            escolhas.append((chave, f'{inicio:%H:%M:%S} – {fim:%H:%M:%S}'))
        self.fields['intervalo'].choices = escolhas

    def clean(self):
        dados = super().clean()
        campos_por_acao = {
            Ajuste.INCLUIR: ('horario',),
            Ajuste.DESCONSIDERAR: ('marcacao',),
            Ajuste.RESTABELECER: ('marcacao',),
            Ajuste.CORRIGIR: ('marcacao', 'horario'),
            Ajuste.CONFIRMAR: ('marcacao',),
            Ajuste.AUSENCIA: ('fim_ausencia',),
            Ajuste.REVOGAR_AUSENCIA: ('ausencia',),
            self.SAIDA_JUSTIFICADA: ('intervalo', 'com_abono'),
        }
        if dados.get('acao') in campos_por_acao:
            campos = campos_por_acao[dados['acao']]
            for nome in ('marcacao', 'horario', 'fim_ausencia', 'ausencia', 'intervalo', 'com_abono'):
                if nome not in campos:
                    dados.pop(nome, None)
                elif not dados.get(nome) and nome not in self.errors:
                    self.add_error(nome, 'Preencha este campo para a ação selecionada.')
        if dados.get('fim_ausencia') and dados['fim_ausencia'] < self.dia:
            self.add_error('fim_ausencia', 'A data final deve ser igual ou posterior ao dia selecionado.')
        return dados
