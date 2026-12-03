CREATE TABLE IF NOT EXISTS public.terminal_ponto_hermes (
    terminal integer PRIMARY KEY REFERENCES public.terminal_ponto(id) ON DELETE CASCADE,
    ultima_amostra bigint NOT NULL,
    ultimo_sinal timestamp NOT NULL,
    ultimo_estado varchar(24) NOT NULL,
    falhas integer NOT NULL DEFAULT 0 CHECK (falhas >= 0),
    incidente varchar(24) NOT NULL DEFAULT '',
    incidente_desde timestamp
);

CREATE TABLE IF NOT EXISTS public.terminal_ponto_hermes_email (
    id serial PRIMARY KEY,
    terminal integer NOT NULL REFERENCES public.terminal_ponto(id) ON DELETE CASCADE,
    estado varchar(24) NOT NULL,
    criado_em timestamp NOT NULL,
    enviado_em timestamp
);

CREATE INDEX IF NOT EXISTS idx_hermes_email_pendente
    ON public.terminal_ponto_hermes_email (id) WHERE enviado_em IS NULL;
