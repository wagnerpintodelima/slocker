BEGIN;

ALTER TABLE public.terminal_ponto_colaborador
    ADD COLUMN jornada integer,
    ADD CONSTRAINT terminal_ponto_colaborador_jornada_fk
        FOREIGN KEY (jornada) REFERENCES public.terminal_ponto_jornada (id) ON DELETE RESTRICT;

CREATE INDEX terminal_ponto_colaborador_jornada_idx
    ON public.terminal_ponto_colaborador (jornada);

COMMIT;
