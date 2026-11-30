CREATE TABLE public.terminal_ponto_jornada (
    id serial PRIMARY KEY,
    client integer NOT NULL REFERENCES public.client (id) ON DELETE RESTRICT,
    nome varchar(80) NOT NULL CHECK (length(trim(nome)) > 0),
    entrada time NOT NULL,
    saida_almoco time,
    retorno_almoco time,
    saida time NOT NULL,
    status boolean NOT NULL DEFAULT true,
    CONSTRAINT terminal_ponto_jornada_client_nome_uniq UNIQUE (client, nome),
    CONSTRAINT terminal_ponto_jornada_horarios_check CHECK (
        entrada < saida AND (
            (saida_almoco IS NULL AND retorno_almoco IS NULL)
            OR (
                saida_almoco IS NOT NULL AND retorno_almoco IS NOT NULL
                AND entrada < saida_almoco AND saida_almoco < retorno_almoco AND retorno_almoco < saida
            )
        )
    )
);
