BEGIN;

CREATE TABLE public.terminal_ponto_calendario (
    id serial PRIMARY KEY,
    client integer NOT NULL REFERENCES public.client (id) ON DELETE RESTRICT,
    data date NOT NULL,
    descricao varchar(100) NOT NULL CHECK (length(btrim(descricao)) > 0),
    tipo varchar(20) NOT NULL CHECK (tipo IN ('feriado', 'folga', 'trabalho', 'facultativo')),
    jornada_prevista boolean NOT NULL,
    justificativa text NOT NULL CHECK (length(btrim(justificativa)) > 0),
    created_at timestamp NOT NULL,
    created_by integer NOT NULL REFERENCES public.auth_user (id) ON DELETE RESTRICT,
    updated_at timestamp NOT NULL,
    updated_by integer NOT NULL REFERENCES public.auth_user (id) ON DELETE RESTRICT,
    CONSTRAINT tp_calendario_empresa_data_uniq UNIQUE (client, data),
    CONSTRAINT tp_calendario_jornada_check CHECK (
        (tipo <> 'trabalho' OR jornada_prevista)
        AND (tipo <> 'folga' OR NOT jornada_prevista)
    )
);

COMMIT;
