"""Configuração do pytest na raiz: só a pasta tests/ é de teste automático (07/12/2026).

Erro que originou: `scripts/tests/` guarda scripts manuais com nome `test_*.py` que chamam `create_app()` ao serem
importados e usam o banco do `.env` (produção). Um `pytest` rodado na raiz importava esses arquivos, e o
`scripts/tests/test_ferramenta.py` gravava uma saída de ferramenta "TESTE DE NOTIFICACAO FERRAMENTA" no primeiro
administrador: 9 entre 24/01 e 05/12/2026, que apareceram como custódia real da BOMBA SAPO 400W do RONALDO no Dashboard
("ninguém retirou isso por essa semana"). Os scripts seguem rodando à mão com `python scripts/tests/<arquivo>.py`.
"""

collect_ignore = ["scripts"]
collect_ignore_glob = ["scripts/*", "scripts/**/*"]
