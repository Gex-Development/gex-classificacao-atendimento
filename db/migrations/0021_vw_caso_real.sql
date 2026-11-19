-- +goose Up
-- Caso real = alguma conversa do caso é real (A3 da revisão caso a caso; decisão do Gabriel em 01/10/2026). Antes valia só
-- a conversa-âncora, e o caso com a 1ª conversa marcada `duplicado` saía inteiro. Mesma regra de motor/caso_real.py.
CREATE OR REPLACE VIEW vw_caso_real AS
SELECT d.id_caso
FROM dim_caso d
WHERE EXISTS (SELECT 1 FROM ponte_caso_conversa p JOIN dim_conversa c ON c.id_conversa = p.id_conversa
              WHERE p.id_caso = d.id_caso AND c.fl_caso_real = 1);

-- +goose Down
DROP VIEW IF EXISTS vw_caso_real;
