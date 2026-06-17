# Spotify Golden 3D Super Deus v13 — Álbuns corrigidos

Correção desta versão:

- Os resultados de pesquisa de álbuns/playlists já não mostram `0 faixas` quando o SpotifyScraper ainda não carregou a tracklist.
- Agora aparece `clica para carregar as faixas` quando o resultado é leve.
- Ao clicar num álbum, a app chama `/api/resolve` e tenta `get_album_info()`/`get_album()` para carregar as músicas.
- Ao clicar numa playlist, a app chama `/api/resolve` e tenta `get_playlist_info()`/`get_playlist()` para carregar as músicas.
- Mantém player Golden, preview, YouTube e letras sem erros técnicos gigantes.

## Como correr

```bash
python -m pip install -r requirements.txt
python api/index.py
```

Abre:

```txt
http://127.0.0.1:5000
```

Depois faz `CTRL + F5` para limpar cache antiga do browser.

## Nota importante

Na pesquisa, o SpotifyScraper pode devolver álbuns/playlists sem a lista de faixas completa. Isso é normal. A lista completa só é carregada quando clicas no item.
