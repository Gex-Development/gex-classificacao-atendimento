-- +goose Up
-- Caso real = alguma conversa real (A3, 01/10) E ao menos uma mensagem do cliente (A1, decisão do Gabriel em 02/10/2026):
-- conversa só nossa, sem resposta do cliente, não é caso real. Mesma regra de motor/caso_real.py.
CREATE OR REPLACE VIEW vw_caso_real AS
SELECT d.id_caso
FROM dim_caso d
WHERE EXISTS (SELECT 1 FROM ponte_caso_conversa p JOIN dim_conversa c ON c.id_conversa = p.id_conversa
              WHERE p.id_caso = d.id_caso AND c.fl_caso_real = 1)
  AND EXISTS (SELECT 1 FROM ponte_caso_conversa p JOIN dim_mensagem m ON m.id_conversa = p.id_conversa
              WHERE p.id_caso = d.id_caso AND m.cd_autor = 'cliente');

-- +goose Down
CREATE OR REPLACE VIEW vw_caso_real AS
SELECT d.id_caso
FROM dim_caso d
WHERE EXISTS (SELECT 1 FROM ponte_caso_conversa p JOIN dim_conversa c ON c.id_conversa = p.id_conversa
              WHERE p.id_caso = d.id_caso AND c.fl_caso_real = 1);
