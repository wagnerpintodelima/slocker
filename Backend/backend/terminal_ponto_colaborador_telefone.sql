ALTER TABLE public.terminal_ponto_colaborador
    ADD COLUMN IF NOT EXISTS telefone varchar(13);
