-- +goose Up
-- B3 "o que ficou na mesa" pode vir 'indefinido' (catálogo) ou sem marca utilizável: grava 'indefinido'.
ALTER TABLE fct_episodio_silencio DROP CHECK ck_fct_episodio_silencio_mesa;
ALTER TABLE fct_episodio_silencio ADD CONSTRAINT ck_fct_episodio_silencio_mesa
  CHECK (cd_na_mesa IN ('oferta','pergunta_dado','encerramento','informacao','indefinido'));

-- +goose Down
ALTER TABLE fct_episodio_silencio DROP CHECK ck_fct_episodio_silencio_mesa;
ALTER TABLE fct_episodio_silencio ADD CONSTRAINT ck_fct_episodio_silencio_mesa
  CHECK (cd_na_mesa IN ('oferta','pergunta_dado','encerramento','informacao'));
