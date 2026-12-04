CREATE TABLE IF NOT EXISTS public.terminal_ponto_temperatura (
    id bigserial PRIMARY KEY,
    terminal integer NOT NULL REFERENCES public.terminal_ponto(id) ON DELETE CASCADE,
    amostra bigint NOT NULL,
    medido_em timestamp NOT NULL,
    temperatura_millic integer NOT NULL CHECK (temperatura_millic BETWEEN -40000 AND 150000),
    UNIQUE (terminal, amostra)
);

CREATE INDEX IF NOT EXISTS idx_ponto_temperatura_terminal_hora
    ON public.terminal_ponto_temperatura (terminal, medido_em);
