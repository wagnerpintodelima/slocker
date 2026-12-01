BEGIN;

CREATE TABLE public.terminal_ponto_saida_justificada (
    id serial PRIMARY KEY,
    saida integer NOT NULL REFERENCES public.terminal_ponto_marcacao_tratada(id) ON DELETE RESTRICT,
    retorno integer NOT NULL REFERENCES public.terminal_ponto_marcacao_tratada(id) ON DELETE RESTRICT,
    minutos_abonados integer NOT NULL DEFAULT 0 CHECK (minutos_abonados >= 0),
    justificativa text NOT NULL CHECK (length(btrim(justificativa)) > 0),
    criado_por integer NOT NULL REFERENCES public.auth_user(id) ON DELETE RESTRICT,
    criado_em timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (saida <> retorno)
);

CREATE INDEX tp_saida_justificada_intervalo_idx
    ON public.terminal_ponto_saida_justificada (saida, retorno, id DESC);

COMMIT;
