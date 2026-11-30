BEGIN;

ALTER TABLE public.terminal_ponto_colaborador ADD COLUMN client integer;

UPDATE public.terminal_ponto_colaborador AS colaborador
SET client = terminal.client
FROM public.terminal_ponto AS terminal
WHERE terminal.id = colaborador.terminal_ponto;

ALTER TABLE public.terminal_ponto_colaborador
    ALTER COLUMN client SET NOT NULL,
    ADD CONSTRAINT tp_colaborador_client_fk
        FOREIGN KEY (client) REFERENCES public.client (id) ON DELETE RESTRICT,
    ADD CONSTRAINT tp_colaborador_client_codigo_uniq UNIQUE (client, codigo);

CREATE TABLE public.terminal_ponto_colaborador_terminal (
    id serial PRIMARY KEY,
    colaborador integer NOT NULL REFERENCES public.terminal_ponto_colaborador (id) ON DELETE CASCADE,
    terminal integer NOT NULL REFERENCES public.terminal_ponto (id) ON DELETE RESTRICT,
    UNIQUE (colaborador, terminal)
);

CREATE INDEX tp_colaborador_terminal_idx
    ON public.terminal_ponto_colaborador_terminal (terminal);

INSERT INTO public.terminal_ponto_colaborador_terminal (colaborador, terminal)
SELECT id, terminal_ponto FROM public.terminal_ponto_colaborador;

ALTER TABLE public.terminal_ponto_marcacao ADD COLUMN terminal integer;

UPDATE public.terminal_ponto_marcacao AS marcacao
SET terminal = colaborador.terminal_ponto
FROM public.terminal_ponto_colaborador AS colaborador
WHERE colaborador.id = marcacao.colaborador;

ALTER TABLE public.terminal_ponto_marcacao
    ALTER COLUMN terminal SET NOT NULL,
    ADD CONSTRAINT tp_marcacao_terminal_fk
        FOREIGN KEY (terminal) REFERENCES public.terminal_ponto (id) ON DELETE RESTRICT;

CREATE INDEX tp_marcacao_terminal_idx ON public.terminal_ponto_marcacao (terminal);

ALTER TABLE public.terminal_ponto_colaborador DROP COLUMN terminal_ponto;

COMMIT;
