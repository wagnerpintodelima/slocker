BEGIN;

CREATE TABLE public.terminal_ponto_marcacao_tratada (
    id serial PRIMARY KEY,
    colaborador integer NOT NULL REFERENCES public.terminal_ponto_colaborador(id) ON DELETE RESTRICT,
    terminal integer REFERENCES public.terminal_ponto(id) ON DELETE RESTRICT,
    original integer UNIQUE REFERENCES public.terminal_ponto_marcacao(id) ON DELETE RESTRICT,
    marcado_em timestamp NOT NULL,
    considerada boolean NOT NULL DEFAULT true
);

CREATE INDEX tp_tratada_colaborador_hora_idx
    ON public.terminal_ponto_marcacao_tratada (colaborador, marcado_em);

CREATE TABLE public.terminal_ponto_ajuste (
    id serial PRIMARY KEY,
    colaborador integer NOT NULL REFERENCES public.terminal_ponto_colaborador(id) ON DELETE RESTRICT,
    marcacao integer REFERENCES public.terminal_ponto_marcacao_tratada(id) ON DELETE RESTRICT,
    substituta integer REFERENCES public.terminal_ponto_marcacao_tratada(id) ON DELETE RESTRICT,
    revoga integer UNIQUE REFERENCES public.terminal_ponto_ajuste(id) ON DELETE RESTRICT,
    acao varchar(20) NOT NULL CHECK (
        acao IN ('incluir', 'desconsiderar', 'restabelecer', 'corrigir', 'confirmar', 'ausencia', 'revogar_ausencia')
    ),
    justificativa text NOT NULL CHECK (length(btrim(justificativa)) > 0),
    inicio_ausencia date,
    fim_ausencia date,
    criado_por integer NOT NULL REFERENCES public.auth_user(id) ON DELETE RESTRICT,
    criado_em timestamp NOT NULL,
    CHECK ((acao = 'corrigir') = (substituta IS NOT NULL)),
    CHECK ((acao = 'revogar_ausencia') = (revoga IS NOT NULL)),
    CHECK ((acao IN ('ausencia', 'revogar_ausencia')) = (marcacao IS NULL)),
    CHECK (
        (acao = 'ausencia' AND inicio_ausencia IS NOT NULL AND fim_ausencia IS NOT NULL
         AND fim_ausencia >= inicio_ausencia)
        OR (acao <> 'ausencia' AND inicio_ausencia IS NULL AND fim_ausencia IS NULL)
    )
);

CREATE INDEX tp_ajuste_colaborador_idx ON public.terminal_ponto_ajuste (colaborador, criado_em);

CREATE FUNCTION public.terminal_ponto_espelhar_marcacao() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO public.terminal_ponto_marcacao_tratada (colaborador, terminal, original, marcado_em)
    VALUES (NEW.colaborador, NEW.terminal, NEW.id, NEW.marcado_em)
    ON CONFLICT (original) DO NOTHING;
    RETURN NEW;
END;
$$;

CREATE TRIGGER terminal_ponto_espelhar_marcacao
AFTER INSERT ON public.terminal_ponto_marcacao
FOR EACH ROW EXECUTE PROCEDURE public.terminal_ponto_espelhar_marcacao();

INSERT INTO public.terminal_ponto_marcacao_tratada (colaborador, terminal, original, marcado_em)
SELECT colaborador, terminal, id, marcado_em FROM public.terminal_ponto_marcacao
ON CONFLICT (original) DO NOTHING;

CREATE FUNCTION public.terminal_ponto_preservar_historico() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Use o tratamento de ponto para ajustar %.', TG_TABLE_NAME;
END;
$$;

CREATE TRIGGER terminal_ponto_preservar_original
BEFORE UPDATE OR DELETE ON public.terminal_ponto_marcacao
FOR EACH ROW EXECUTE PROCEDURE public.terminal_ponto_preservar_historico();

CREATE TRIGGER terminal_ponto_preservar_ajuste
BEFORE UPDATE OR DELETE ON public.terminal_ponto_ajuste
FOR EACH ROW EXECUTE PROCEDURE public.terminal_ponto_preservar_historico();

COMMIT;
